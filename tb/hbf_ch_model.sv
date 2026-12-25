// hbf_ch_model: behavioural HBF channel behind four AXI read ports.
//
// Follows OCP HBF v0.7.0 where it speaks: 4 KiB pages, two cache buffers per
// bank, one sense at a time per bank in arrival order, out-of-order completion
// across IDs, Table 12 status in RUSER. The array read time (cfg_tr) and the
// fixed latency (cfg_lat) are not in the spec and are inputs here.
// A bank that keeps its word lines charged senses the next page of the open word
// line in cfg_tr_wl and another page of the open block in cfg_tr_blk; zero turns
// this off and every page costs cfg_tr.
// A test can have pages "not there yet" (later_*): from the first question on they are answered with 0xA (only
// some of the 64 beats), 0x9 or 0x2 for a while.
// The link is a token bucket shared by the four ports: 192 bytes per 1 GHz
// cycle is the 75%-efficient SG3 channel of Table 2.
`default_nettype none
module hbf_ch_model #(
    parameter int BANK_LG = 6,                  // banks per channel
    parameter int MEM_LG  = 14,                 // backing store, 64-byte words
    parameter int WL_PAGES  = 8,                // 4 KiB pages per word line
    parameter int BLK_WLS   = 232               // word lines per erase block
) (
    input  wire                clk,
    input  wire                rst_n,
    input  wire  [15:0]        cfg_tr,
    input  wire  [15:0]        cfg_tr_blk, cfg_tr_wl,
    input  wire  [15:0]        cfg_lat,
    input  wire  [9:0]         cfg_rate,        // link bytes per cycle
    input  wire                cfg_shuffle,     // interleave beats of different pages
    input  wire  [9:0]         cfg_retry_pm,    // UECC-retry pages per 1000 senses
    input  wire  [9:0]         cfg_cecc_pm,     // refresh-advised pages per 1000 senses
    input  wire  [9:0]         cfg_stall_pm,    // cycles per 1000 with ARREADY low
    input  wire  [23:0]        cfg_bad_page,    // this page always fails (all ones: none)
    input  wire                cfg_use_mem,

    input  wire  [3:0]         ar_valid,
    output logic [3:0]         ar_ready,
    input  wire  [3:0][13:0]   ar_id,
    input  wire  [3:0][35:0]   ar_addr,
    input  wire  [3:0][7:0]    ar_len,
    input  wire  [3:0][8:0]    ar_user,
    output logic [3:0]         r_valid,
    input  wire  [3:0]         r_ready,
    output logic [3:0][13:0]   r_id,
    output logic [3:0][511:0]  r_data,
    output logic [3:0][8:0]    r_user,

    output logic [7:0]         viol,            // host broke a rule, sticky, one bit each
    output logic [31:0]        senses,
    output logic [31:0]        opens,           // senses that had to open a block
    output logic [47:0]        sense_ns         // bank time spent sensing
);
    localparam int NB = 1 << BANK_LG;

    logic [511:0] mem [1 << MEM_LG];
    string fn;
    initial if ($value$plusargs("mem=%s", fn)) $readmemh(fn, mem);

    function automatic logic [511:0] pattern(input logic [23:0] page, input logic [5:0] beat);
        for (int j = 0; j < 16; j++) pattern[j*32 +: 32] = {2'b0, page, beat} ^ (32'(j) * 32'h9E37_79B9);
    endfunction
    function automatic int unsigned hash(input logic [23:0] page, input int unsigned salt);
        hash = {8'd0, page} * 32'h9E37_79B1 ^ (salt * 32'h85EB_CA77);
        hash ^= hash >> 15; hash *= 32'h2C1B_3C6D; hash ^= hash >> 12;
    endfunction

    // pages that are not there yet: how many per 1000, for how many ns after the first question
    int unsigned later_pm /* verilator public_flat_rw */ = 0, later_ns /* verilator public_flat_rw */ = 0;
    int unsigned nlater   /* verilator public_flat_rw */ = 0;      // answers of this kind, in pages
    bit [23:0]   later_page /* verilator public_flat_rw */ = '1;   // one page chosen by hand
    longint      first_ask [bit [23:0]];
    bit          told_later [bit [23:0]];       // the last answer was "later": the next question starts at stage 0

    // two entries per bank = the two cache buffers
    typedef struct {
        bit         v, ready, burst;
        bit [23:0]  page;
        bit [1:0]   port;
        bit [13:0]  id;                         // of the burst; single reads: {id[13:6], beat}
        bit [63:0]  req, sent;
        bit [2:0]   stage, rstage;
        bit [3:0]   st;
        bit [63:0]  miss;                       // beats that have this status, the others are good
        longint     t;                          // earliest sense start
    } ent_t;
    ent_t           ent  [NB][2];
    bit             old  [NB];                  // which entry arrived first
    bit             busy [NB], who [NB];
    longint         tend [NB];
    int             lwl  [NB];                  // open word line, -1 = none
    longint         now;
    int             q    [4][1024];             // ready pages per port, bank*2+entry
    int             qw [4], qr [4];
    int             cx [4][2];                  // pages being streamed, -1 = none
    int             credit, rot, start, nsense, nopen;
    longint         nbusy;

    // array time of the next page on a bank, and the word line it leaves open
    function automatic int sense_time(input int b, input bit [23:0] page);
        automatic int wl = (int'(page) >> BANK_LG) / WL_PAGES;
        sense_time = int'(cfg_tr);
        if (cfg_tr_wl != 0 && lwl[b] >= 0)
            if (wl == lwl[b])                              sense_time = int'(cfg_tr_wl);
            else if (wl / BLK_WLS == lwl[b] / BLK_WLS)     sense_time = int'(cfg_tr_blk);
        lwl[b] = wl;
    endfunction

    task automatic accept(input int p);
        automatic bit [23:0] pg = ar_addr[p][35:12];
        automatic bit [5:0]  bt = ar_addr[p][11:6];
        automatic int        b  = int'(pg[BANK_LG-1:0]);
        automatic bit        bu = ar_len[p] != 0;
        automatic bit [63:0] rq = bu ? '1 : (64'd1 << bt);
        automatic int        e  = -1;
        if (bu && (bt != 0 || ar_len[p] != 8'd63)) viol[2] <= 1'b1;
        if (ar_user[p][1:0] != 0 || ar_user[p][5:3] != 0) viol[3] <= 1'b1;
        if (told_later.exists(pg) && ar_user[p][8:6] != 0) viol[4] <= 1'b1;
        for (int i = 0; i < 2; i++) if (ent[b][i].v && ent[b][i].page == pg && !(&ent[b][i].req)) e = i;
        if (e >= 0) begin
            if ((ent[b][e].req & rq) != 0) viol[1] <= 1'b1;
            ent[b][e].req |= rq;
        end else begin
            for (int i = 0; i < 2; i++) if (!ent[b][i].v && e < 0) e = i;
            if (e < 0) viol[0] <= 1'b1;         // third page on a bank
            else begin
                ent[b][e] = '{v:1, ready:0, burst:bu, page:pg, port:2'(p), id:ar_id[p], req:rq,
                              sent:0, stage:ar_user[p][8:6], rstage:0, st:0, miss:'1, t:now + longint'(cfg_lat)};
                if (!ent[b][1-e].v) old[b] = bit'(e);
            end
        end
    endtask

    task automatic finish_sense(input int b);
        automatic int e = int'(who[b]);
        automatic int unsigned h = hash(ent[b][e].page, 32'(ent[b][e].stage));
        automatic int unsigned g = hash(ent[b][e].page, 77);
        busy[b] = 0;
        ent[b][e].ready = 1;
        if (!first_ask.exists(ent[b][e].page)) first_ask[ent[b][e].page] = now;
        told_later.delete(ent[b][e].page);
        if ((g % 1000 < later_pm || ent[b][e].page == later_page) && now - first_ask[ent[b][e].page] < longint'(later_ns)) begin
            told_later[ent[b][e].page] = 1;
            ent[b][e].st = (g >> 12) % 4 == 0 ? 4'h2 : (g >> 12) % 4 == 1 ? 4'h9 : 4'hA;
            if (ent[b][e].st == 4'hA) ent[b][e].miss = 64'd1 << ((g >> 16) % 64) | {$urandom, $urandom} & {$urandom, $urandom};
            nlater++;
        end else if (ent[b][e].page == cfg_bad_page) begin
            ent[b][e].st = 4'h8; ent[b][e].rstage = 3'd1;
        end else if (h % 1000 < 32'(cfg_retry_pm) && ent[b][e].stage < 3'd3) begin
            ent[b][e].st = 4'h6; ent[b][e].rstage = ent[b][e].stage + 3'd1;
        end else if ((h >> 10) % 1000 < 32'(cfg_cecc_pm)) begin
            ent[b][e].st = 4'h5; ent[b][e].rstage = 3'd2;
        end
        q[ent[b][e].port][qw[ent[b][e].port]] = b*2 + e;
        qw[ent[b][e].port] = (qw[ent[b][e].port] + 1) % 1024;
        nsense++;                               // several banks can finish in one cycle
    endtask

    task automatic send(input int p, input int k);
        automatic int b = cx[p][k] / 2, e = cx[p][k] % 2, bt = -1;
        for (int i = 63; i >= 0; i--) if (ent[b][e].req[i] && !ent[b][e].sent[i]) bt = i;
        if (bt < 0) return;
        r_valid[p] <= 1'b1;
        r_id[p]    <= {ent[b][e].id[13:6], ent[b][e].burst ? ent[b][e].id[5:0] : 6'(bt)};
        r_user[p]  <= ent[b][e].miss[bt] ? {ent[b][e].rstage, ent[b][e].st, 2'b00} : '0;
        r_data[p]  <= (ent[b][e].st inside {4'h0, 4'h5}) || !ent[b][e].miss[bt]
                    ? (cfg_use_mem ? mem[MEM_LG'({ent[b][e].page, 6'(bt)})] : pattern(ent[b][e].page, 6'(bt)))
                    : {16{32'hDEAD_BEEF}};
        credit -= 64;
        ent[b][e].sent[bt] = 1;
        if (&ent[b][e].sent) begin
            ent[b][e].v = 0;
            old[b]   = bit'(1 - e);
            cx[p][k] = -1;
        end
    endtask

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int b = 0; b < NB; b++) begin
                ent[b][0].v = 0; ent[b][1].v = 0; busy[b] = 0; old[b] = 0; lwl[b] = -1;
            end
            for (int p = 0; p < 4; p++) begin
                qw[p] = 0; qr[p] = 0; cx[p][0] = -1; cx[p][1] = -1;
            end
            now = 0; credit = 0; rot = 0; nsense = 0; nopen = 0; nbusy = 0;
            ar_ready <= '0;
            r_valid  <= '0;
            viol     <= '0;
            senses   <= '0;
            opens    <= '0;
            sense_ns <= '0;
        end else begin
            now++;
            for (int p = 0; p < 4; p++) begin
                if (ar_valid[p] && ar_ready[p]) accept(p);
                ar_ready[p] <= $urandom_range(999) >= 32'(cfg_stall_pm);
            end
            for (int b = 0; b < NB; b++) begin
                if (busy[b] && now >= tend[b]) finish_sense(b);
                if (!busy[b]) begin
                    automatic int e = int'(old[b]);
                    if (!(ent[b][e].v && !ent[b][e].ready)) e = 1 - e;
                    if (ent[b][e].v && !ent[b][e].ready && now >= ent[b][e].t) begin
                        automatic int tr = sense_time(b, ent[b][e].page);
                        busy[b] = 1; who[b] = bit'(e); tend[b] = now + longint'(tr);
                        nbusy += longint'(tr);
                        if (tr == int'(cfg_tr)) nopen++;
                    end
                end
            end
            credit = (credit + int'(cfg_rate) > 512) ? 512 : credit + int'(cfg_rate);
            // round robin by beats: the next turn starts after the last lane served
            start = rot;
            for (int i = 0; i < 4; i++) begin
                automatic int p = (start + i) % 4;
                for (int k = 0; k < 2; k++)
                    if (cx[p][k] < 0 && qr[p] != qw[p] && (k == 0 || cfg_shuffle)) begin
                        cx[p][k] = q[p][qr[p]];
                        qr[p] = (qr[p] + 1) % 1024;
                    end
                if (r_ready[p] || !r_valid[p]) begin
                    automatic int k = (cfg_shuffle && $urandom_range(1) == 1 && cx[p][1] >= 0) ? 1 : 0;
                    if (cx[p][k] < 0) k = 1 - k;
                    r_valid[p] <= 1'b0;
                    if (cx[p][k] >= 0 && credit >= 64) begin
                        send(p, k);
                        rot = (p + 1) % 4;
                    end
                end
            end
            senses   <= 32'(nsense);
            opens    <= 32'(nopen);
            sense_ns <= 48'(nbusy);
        end
endmodule
`default_nettype wire
