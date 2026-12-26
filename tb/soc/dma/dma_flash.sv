// dma_flash: a channel of the HBF behind its four AXI ports, reads and writes, a model.
//
// Reads as in tb/hbf_ch_model.sv: two pages per plane, one sense at a time, any order between pages, status in RUSER. Writes after the headers of
// rtl/hbf/hbf_wr_core.sv and hbf_blk.sv, as far as a host can see them:
//   - a page (4 KiB, in as many bursts as the host likes) waits until all of it is there, it is its turn in the block and its plane is free
//   - page 0 erases first; the pages of a block follow each other; a plane that erases or programs senses nothing
//   - KEEP: until the last page of a block is written, pages that have not been written again are read from the old block
//   - a read of a page that waits gets 0xA, or the new data as far as they have arrived
//   - answers: 0 stored, 1 behind the capacity, 2 twice, 3 bad fields, 4 no room, 6/1 the page before is missing, 6/2 the block has failed, 7 failed, 9 too hot
// Contents are sparse: what nobody wrote is fill(0, {page, beat}). The test names pages that cannot be read (+work=/lost.txt) and programs that
// fail (pfail.txt: page, how often). soft.txt: page and how often it is given up although it is good (fault NEW-RD-1 of the base die).
// Every program goes to flash.out with its start and end, every answer that is not 0 as well.
`default_nettype none
module dma_flash import dma_tb_pkg::*; #(
    parameter int PL_LG  = 7,                   // planes of the channel
    parameter int BLK_LG = 3                    // pages of a block
) (
    input  wire               clk,
    input  wire               rst_n,
    input  longint            t_now,            // cycle of the bench, goes on during a reset
    input  wire               cfg_half,         // rate tests: a block that nobody has written yet goes on with whatever page comes first
    input  wire  [31:0]       cfg_tr, cfg_lat, cfg_tprog, cfg_terase,
    input  wire  [9:0]        cfg_rate,         // bytes per cycle to the host
    input  wire               cfg_shuffle,      // beats of two pages of a port mixed
    input  wire  [9:0]        cfg_retry_pm, cfg_cecc_pm,        // pages per 1,000 that need a further level, that ask for a refresh
    input  wire  [9:0]        cfg_stall_pm, cfg_wstall_pm,      // cycles per 1,000 without ARREADY; without AWREADY or WREADY
    input  wire  [9:0]        cfg_full_pm,      // writes per 1,000 that find no room (0x4)
    input  wire  [19:0]       cfg_hot_ppm,      // per million cycles: it gets too hot for up to 8,191 cycles (0x9)
    input  wire  [19:0]       cfg_link_ppm,     // the same: the link stands still both ways, for up to 8,191 cycles
    input  wire  [15:0]       cfg_stop,         // not 0: it stands still for the second half of every so many cycles; then many answers come at once
    input  wire               cfg_keep,
    input  wire  [24:0]       cfg_cap,          // pages of the channel
    input  wire  [7:0]        cfg_max_units, cfg_max_prog, cfg_max_erase,
    input  wire               dump,             // changes: write flash_mem.out
    input  wire  [3:0]        ar_valid,
    output logic [3:0]        ar_ready,
    input  wire  [3:0][13:0]  ar_id,
    input  wire  [3:0][35:0]  ar_addr,
    input  wire  [3:0][7:0]   ar_len,
    input  wire  [3:0][8:0]   ar_user,
    output logic [3:0]        r_valid,
    input  wire  [3:0]        r_ready,
    output logic [3:0][13:0]  r_id,
    output logic [3:0][511:0] r_data,
    output logic [3:0][8:0]   r_user,
    input  wire  [3:0]        aw_valid,
    output logic [3:0]        aw_ready,
    input  wire  [3:0][66:0]  aw,               // {id, addr, len, user}
    input  wire  [3:0]        w_valid,
    output logic [3:0]        w_ready,
    input  wire  [3:0][511:0] w,
    output logic [3:0]        b_valid,
    output logic [3:0][25:0]  b_d,              // {id, resp, user}; always taken
    output logic [9:0]        viol,             // the host broke a rule, sticky
    output logic [31:0]       n_sense, n_prog, n_erase,
    output logic [7:0]        max_plane         // most pages for one plane that waited or were written at the same time
);
    localparam int NB = 1 << PL_LG, NU = NB > 64 ? NB : 64, PIB = 1 << BLK_LG;        // the base die has 64 places for pages (UN_LG = 6); cfg_max_units sets how many are used here, so that more can be tried
    longint now;
    string  dir;
    int     fo;

    // ------------------------------------------------------------ contents and blocks
    logic [511:0] mem [longint];                // {copy of a block, page in it, beat}
    int           st [int], nxt [int], cur [int], old [int];    // of a block of the host: 0 full, 1 being written, 2 failed; next page; its copy, the one before
    int           copies;
    int           lost [int], pfail [int], alarm [int];
    function automatic int blk(input int pg);  return {8'd0, 24'(pg)} >> (PL_LG + BLK_LG) << PL_LG | (pg & (NB - 1)); endfunction
    function automatic int idx(input int pg);  return (pg >> PL_LG) & (PIB - 1); endfunction
    function automatic int copy(input int pg);  // which copy of the block a read of this page goes to; -1: blank
        automatic int k = blk(pg);
        if (!st.exists(k)) return k;
        if (st[k] == 0 || idx(pg) < nxt[k]) return cur[k];
        return old[k];
    endfunction
    function automatic logic [511:0] get(input int c, input int pg, input int bt);
        automatic longint a = longint'(c) << (BLK_LG + 6) | longint'(int'(idx(pg) * 64 + bt));
        if (mem.exists(a)) return mem[a];
        return fill(0, 32'(pg * 64 + bt));      // only copies from before the test have pages that nobody wrote
    endfunction

    // ------------------------------------------------------------ pages that wait for their program
    typedef struct {bit v, ok, run; int pg, code; longint seq; bit [63:0] got; int ncmd;} unit_t;
    unit_t        un [NU];
    logic [511:0] ub [NU*64];
    int           pend [int];                   // page -> unit
    longint       seq;
    int           nun, nprog, nerase, hot, still;
    typedef struct {int u; bit [13:0] id; bit [1:0] user; int left, bt; bit fin; int code;} wcmd_t;     // u = -1: refused
    wcmd_t        wq [4][$];                    // commands of a port in order, until answered
    int           wi [4];                       // the one that takes beats now

    // ------------------------------------------------------------ reads
    typedef struct {bit v, ready, burst; bit [23:0] pg; bit [1:0] port; bit [13:0] id; bit [63:0] sent, miss; bit [2:0] stage, rstage; bit [3:0] code; int c, u; longint t;} ent_t;
    ent_t   ent [NB][2];
    bit     first [NB], who [NB], turn [NB];    // turn: the plane has just written, a read comes first
    int     act [NB];                           // 0 free, 1 senses, 2 writes
    int     pu [NB];
    longint tend [NB];
    int     q [4][$];                           // pages of a port whose sense has ended: plane * 2 + entry
    int     cx [4][2];
    int     credit, rot;
    function automatic int unsigned hash(input bit [23:0] pg, input int unsigned salt);
        hash = {8'd0, pg} * 32'h9E37_79B1 ^ (salt * 32'h85EB_CA77);
        hash ^= hash >> 15; hash *= 32'h2C1B_3C6D; hash ^= hash >> 12;
    endfunction

    task automatic accept(input int p);
        automatic bit [23:0] pg = ar_addr[p][35:12];
        automatic int b = int'(pg) & (NB - 1), e = -1;
        if (ar_addr[p][11:0] != 0 || ar_len[p] != 8'd63) viol[2] <= 1'b1;
        if (ar_user[p][1:0] != 0 || ar_user[p][5:3] != 0) viol[3] <= 1'b1;
        if (pg[1:0] != 2'(p)) viol[4] <= 1'b1;
        for (int i = 0; i < 2; i++) if (!ent[b][i].v && e < 0) e = i;
        for (int i = 0; i < 2; i++) if (ent[b][i].v && ent[b][i].pg == pg && ent[b][i].id == ar_id[p]) viol[1] <= 1'b1;
        if (e < 0) viol[0] <= 1'b1;             // third page of a plane
        else begin
            ent[b][e] = '{v: 1, ready: 0, burst: 1, pg: pg, port: 2'(p), id: ar_id[p], sent: 0, miss: 0, stage: ar_user[p][8:6], rstage: 0, code: 0, c: 0, u: -1, t: now + longint'(cfg_lat)};
            if (!ent[b][1-e].v) first[b] = bit'(e);
        end
    endtask
    // what a read gets is settled when its sense starts, or without one
    function automatic bit no_sense(input int b, input int e);
        automatic int pg = int'(ent[b][e].pg);
        if (32'(pg) >= 32'(cfg_cap)) begin ent[b][e].code = 4'h1; ent[b][e].miss = '1; return 1; end
        if (hot != 0) begin ent[b][e].code = 4'h9; ent[b][e].rstage = 3'd1; ent[b][e].miss = '1; return 1; end
        if (pend.exists(pg)) begin
            ent[b][e].code = 4'hA; ent[b][e].u = pend[pg];
            ent[b][e].miss = $urandom_range(1) == 1 ? '1 : ~un[pend[pg]].got;
            return 1;
        end
        ent[b][e].c = copy(pg);
        if (ent[b][e].c < 0) begin ent[b][e].code = 4'h7; ent[b][e].miss = '1; return 1; end
        return 0;
    endfunction
    task automatic ready(input int b, input int e);
        ent[b][e].ready = 1;
        q[ent[b][e].port].push_back(b*2 + e);
    endtask
    logic [511:0] fwd [NB*2*64];                // beats out of a unit, taken when the read was settled
    task automatic sensed(input int b);
        automatic int e = int'(who[b]);
        automatic int unsigned h = hash(ent[b][e].pg, 32'(ent[b][e].stage));
        if (lost.exists(int'(ent[b][e].pg)) && ent[b][e].c < (1 << 24)) begin
            ent[b][e].code = ent[b][e].stage < 3'd2 ? 4'h6 : 4'h4;
            ent[b][e].rstage = ent[b][e].stage + 3'd1; ent[b][e].miss = '1;
        end else if (alarm.exists(int'(ent[b][e].pg)) && alarm[int'(ent[b][e].pg)] > 0) begin
            ent[b][e].code = 4'h4; ent[b][e].rstage = ent[b][e].stage + 3'd1; ent[b][e].miss = '1;
            alarm[int'(ent[b][e].pg)]--;
        end else if (h % 1000 < 32'(cfg_retry_pm) && ent[b][e].stage < 3'd3) begin
            ent[b][e].code = 4'h6; ent[b][e].rstage = ent[b][e].stage + 3'd1; ent[b][e].miss = '1;
        end else if ((h >> 10) % 1000 < 32'(cfg_cecc_pm)) begin
            ent[b][e].code = 4'h5; ent[b][e].rstage = 3'd2;
        end
        ready(b, e);
    endtask
    task automatic send(input int p, input int k);
        automatic int b = cx[p][k] / 2, e = cx[p][k] % 2, bt = -1;
        automatic bit bad;
        /* verilator unroll_disable */ for (int i = 63; i >= 0; i--) if (!ent[b][e].sent[i]) bt = i;
        bad = ent[b][e].miss[bt];
        r_valid[p] <= 1'b1;
        r_id[p]    <= ent[b][e].id;
        r_user[p]  <= bad || ent[b][e].code == 4'h5 ? {ent[b][e].rstage, ent[b][e].code, 2'b00} : '0;
        r_data[p]  <= bad ? {16{32'hDEAD_BEEF}} : ent[b][e].u >= 0 ? fwd[(b*2 + e)*64 + bt] : get(ent[b][e].c, int'(ent[b][e].pg), bt);
        credit -= 64;
        ent[b][e].sent[bt] = 1;
        if (&ent[b][e].sent) begin
            ent[b][e].v = 0;
            first[b] = bit'(1 - e);
            cx[p][k] = -1;
        end
    endtask

    // ------------------------------------------------------------ writes
    task automatic take_aw(input int p);
        automatic logic [13:0] id;
        automatic logic [35:0] ad;
        automatic logic [7:0]  len;
        automatic logic [8:0]  us;
        automatic int pg, k, i, u, code, want, npl;
        automatic wcmd_t c;
        {id, ad, len, us} = aw[p];
        pg = int'(ad[35:12]); k = blk(pg); i = idx(pg); u = -1; code = 0;
        if (us != 0 || ad[5:0] != 0 || int'(ad[11:6]) + int'(len) > 63) begin code = 3; viol[5] <= 1'b1; end
        else if (pg >= int'(cfg_cap)) code = 1;
        else if (hot != 0) code = 'h19;
        else if (pend.exists(pg) && !un[pend[pg]].run) begin
            u = pend[pg];
            /* verilator unroll_disable */ for (int t = 0; t <= int'(len); t++) if (un[u].got[int'(ad[11:6]) + t]) code = 2;
        end else if (nun >= int'(cfg_max_units) || nun >= NU || $urandom_range(999) < 32'(cfg_full_pm)) code = 4;
        else begin
            automatic longint last = -1;
            if (cfg_half && !st.exists(k)) begin st[k] = 1; nxt[k] = i; cur[k] = k; old[k] = k; end
            want = st.exists(k) && st[k] == 1 ? nxt[k] : st.exists(k) && st[k] == 2 ? -1 : PIB;
            /* verilator unroll_disable */ for (int t = 0; t < NU; t++) if (un[t].v && !un[t].ok && blk(un[t].pg) == k && un[t].seq > last) begin last = un[t].seq; want = idx(un[t].pg) + 1; end
            if (i != 0 && want == -1)    code = 'h26;
            else if (i != 0 && i < want) begin code = 2; viol[6] <= 1'b1; end
            else if (i != 0 && i > want) begin code = 'h16; viol[7] <= 1'b1; end
        end
        if (code == 0 && u < 0) begin
            /* verilator unroll_disable */ for (int t = NU-1; t >= 0; t--) if (!un[t].v) u = t;
            un[u] = '{v: 1, ok: 0, run: 0, pg: pg, code: 0, seq: seq, got: 0, ncmd: 0};
            seq++; nun++;
            pend[pg] = u;
            npl = 0;
            /* verilator unroll_disable */ for (int t = 0; t < NU; t++) if (un[t].v && (un[t].pg & (NB-1)) == (pg & (NB-1))) npl++;
            if (npl > int'(max_plane)) max_plane <= 8'(npl);
        end
        if (code != 0) u = -1; else un[u].ncmd++;
        c = '{u: u, id: id, user: us[1:0], left: int'(len) + 1, bt: int'(ad[11:6]), fin: 0, code: code};
        wq[p].push_back(c);
        if (code != 0) $fwrite(fo, "R %0d %0d %0d\n", pg, code, now);
    endtask
    task automatic take_w(input int p);
        if (wi[p] >= wq[p].size()) viol[8] <= 1'b1;                     // a beat before its command
        else begin
            automatic int u = wq[p][wi[p]].u, bt = wq[p][wi[p]].bt;
            if (u >= 0) begin ub[u*64 + bt] = w[p]; un[u].got[bt] = 1; end
            wq[p][wi[p]].bt++;
            wq[p][wi[p]].left--;
            if (wq[p][wi[p]].left == 0) begin
                if (u < 0) wq[p][wi[p]].fin = 1;
                wi[p]++;
            end
        end
    endtask
    task automatic close(input int u, input int code);                  // the end of a page: all its commands have their answer
        un[u].ok = 1; un[u].code = code;
        if (pend.exists(un[u].pg) && pend[un[u].pg] == u) pend.delete(un[u].pg);
        for (int p = 0; p < 4; p++) foreach (wq[p][i]) if (wq[p][i].u == u) begin
            wq[p][i].code = code;
            if (wq[p][i].left == 0) wq[p][i].fin = 1;
            else wq[p][i].u = -1;                                       // the rest of its beats goes nowhere
        end
        if (code != 0) $fwrite(fo, "R %0d %0d %0d\n", un[u].pg, code, now);
        un[u].v = 0; nun--;
    endtask
    task automatic start_prog(input int b, input int u);
        automatic int k = blk(un[u].pg), i = idx(un[u].pg);
        act[b] = 2; pu[b] = u; un[u].run = 1;
        tend[b] = now + longint'(cfg_tprog) + (i == 0 ? longint'(cfg_terase) : 0);
        if (i == 0) begin
            nerase++; n_erase <= n_erase + 1;
            if (!cfg_keep) begin old[k] = -1; cur[k] = -1; st[k] = 1; nxt[k] = 0; end
        end
        nprog++; n_prog <= n_prog + 1;
    endtask
    task automatic end_prog(input int b);
        automatic int u = pu[b], pg = un[u].pg, k = blk(pg), i = idx(pg);
        automatic bit bad = pfail.exists(pg) && pfail[pg] > 0;
        automatic longint t0 = tend[b] - longint'(cfg_tprog) - (i == 0 ? longint'(cfg_terase) : 0);
        act[b] = 0; turn[b] = 1; nprog--;
        if (i == 0) nerase--;
        $fwrite(fo, "P %0d %0d %0d %0d %0d\n", pg, t0, tend[b], i == 0 ? 1 : 0, bad ? 7 : 0);
        if (bad) begin
            pfail[pg]--;
            if (!st.exists(k)) begin st[k] = 2; nxt[k] = PIB; cur[k] = k; old[k] = k; end     // as before
            else st[k] = 2;
            /* verilator unroll_disable */ for (int t = 0; t < NU; t++) if (un[t].v && t != u && blk(un[t].pg) == k && idx(un[t].pg) != 0) close(t, 'h26);
            close(u, 7);
        end else begin
            if (i == 0) begin
                automatic bit was = st.exists(k);
                if (cfg_keep && (!was || st[k] == 0)) old[k] = was ? cur[k] : k;     // a rewrite that starts again keeps the one from before
                cur[k] = (1 << 24) + copies; copies++;
                st[k] = 1;
            end
            /* verilator unroll_disable */ for (int t = 0; t < 64; t++) mem[longint'(cur[k]) << (BLK_LG + 6) | longint'(int'(i * 64 + t))] = ub[u*64 + t];
            nxt[k] = i + 1;
            if (i == PIB - 1) st[k] = 0;
            close(u, 0);
        end
    endtask

    task automatic cut(input int b);            // a reset in the middle of a program or an erase: the block has to be written again from its first page
        automatic int k = blk(un[pu[b]].pg), i = idx(un[pu[b]].pg);
        if (i != 0) st[k] = 2;
        else if (cfg_keep && !st.exists(k)) begin st[k] = 2; nxt[k] = PIB; cur[k] = k; old[k] = k; end
        else if (cfg_keep && st[k] == 0) begin st[k] = 2; nxt[k] = PIB; end                 // what was there before is there still
        else st[k] = 2;
        $fwrite(fo, "C %0d\n", un[pu[b]].pg);
    endtask
    task automatic show();                      // what waits, when nothing moves any more
        $display("flash: %0d units, %0d programs, heat %0d", nun, nprog, hot);
        /* verilator unroll_disable */ for (int u = 0; u < NU; u++) if (un[u].v) $display("  unit %0d: page %0d run %0d beats %0d", u, un[u].pg, un[u].run, $countones(un[u].got));
        for (int p = 0; p < 4; p++) begin
            $display("  port %0d: %0d commands without an answer, beats go to number %0d, %0d pages ready", p, wq[p].size(), wi[p], q[p].size());
            if (wq[p].size() != 0) $display("    first: unit %0d, %0d beats missing, ended %0d, code %h", wq[p][0].u, wq[p][0].left, wq[p][0].fin, wq[p][0].code);
        end
        /* verilator unroll_disable */ for (int b = 0; b < NB; b++) for (int e = 0; e < 2; e++) if (ent[b][e].v) $display("  plane %0d does %0d: read of page %0d, ready %0d, code %h, %0d beats sent", b, act[b], ent[b][e].pg, ent[b][e].ready, ent[b][e].code, $countones(ent[b][e].sent));
    endtask
    initial begin
        int f, a, n;
        if (!$value$plusargs("work=%s", dir)) dir = ".";
        fo = $fopen({dir, "/flash.out"}, "w");
        f = $fopen({dir, "/lost.txt"}, "r");
        if (f != 0) begin while ($fscanf(f, "%d", a) == 1) lost[a] = 1; $fclose(f); end
        f = $fopen({dir, "/soft.txt"}, "r");
        if (f != 0) begin while ($fscanf(f, "%d %d", a, n) == 2) alarm[a] = n; $fclose(f); end
        f = $fopen({dir, "/pfail.txt"}, "r");
        if (f != 0) begin while ($fscanf(f, "%d %d", a, n) == 2) pfail[a] = n; $fclose(f); end
        copies = 0;
    end
    logic dump_q = 1'b0;
    always @(posedge clk) begin                 // all pages of every block that somebody wrote to
        dump_q <= dump;
        if (dump != dump_q) begin
            automatic int f = $fopen({dir, "/flash_mem.out"}, "w");
            automatic int k;
            if (st.first(k) != 0) do begin /* verilator unroll_disable */ for (int i = 0; i < PIB; i++) begin
                automatic int pg = (k >> PL_LG) << (PL_LG + BLK_LG) | i << PL_LG | (k & (NB-1)), c = copy(pg);
                $fwrite(f, "%0d %0d", pg, c < 0 ? 0 : 1);
                if (c >= 0) begin /* verilator unroll_disable */ for (int t = 0; t < 64; t++) $fwrite(f, " %h", get(c, pg, t)); end
                $fwrite(f, "\n");
            end end while (st.next(k) != 0);
            $fclose(f);
            $fflush(fo);
        end
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            /* verilator unroll_disable */ for (int b = 0; b < NB; b++) begin
                if (act[b] == 2) cut(b);
                ent[b][0].v = 0; ent[b][1].v = 0; first[b] = 0; act[b] = 0; turn[b] = 0;
            end
            for (int p = 0; p < 4; p++) begin
                q[p].delete(); wq[p].delete(); wi[p] = 0; cx[p][0] = -1; cx[p][1] = -1;
            end
            /* verilator unroll_disable */ for (int u = 0; u < NU; u++) un[u].v = 0;
            pend.delete();
            now = t_now; credit = 0; rot = 0; nun = 0; nprog = 0; nerase = 0; hot = 0; still = 0; seq = 0;
            {ar_ready, r_valid, aw_ready, w_ready, b_valid} <= '0;
            viol <= '0; n_sense <= 0; n_prog <= 0; n_erase <= 0; max_plane <= 0;
        end else begin
            now = t_now;
            if (still != 0) still--;
            else if (cfg_stop != 0 && now % 64'(cfg_stop) == 64'(cfg_stop) / 2) still = int'(cfg_stop) / 2;
            else if (cfg_link_ppm != 0 && $urandom_range(999_999) < 32'(cfg_link_ppm)) still = int'($urandom_range(8191, 1));
            for (int p = 0; p < 4; p++) begin
                if (ar_valid[p] && ar_ready[p]) accept(p);
                if (aw_valid[p] && aw_ready[p]) take_aw(p);
                if (w_valid[p] && w_ready[p])   take_w(p);
                ar_ready[p] <= still == 0 && $urandom_range(999) >= 32'(cfg_stall_pm);
                aw_ready[p] <= still == 0 && $urandom_range(999) >= 32'(cfg_wstall_pm);
                w_ready[p]  <= still == 0 && wi[p] < wq[p].size() && $urandom_range(999) >= 32'(cfg_wstall_pm);   // a beat waits for its command
            end
            // heat: all that waits is turned away
            if (hot != 0) hot--;
            else if (cfg_hot_ppm != 0 && $urandom_range(999_999) < 32'(cfg_hot_ppm)) begin
                hot = int'($urandom_range(8191, 1));
                /* verilator unroll_disable */ for (int u = 0; u < NU; u++) if (un[u].v && !un[u].run) close(u, 'h19);
            end
            /* verilator unroll_disable */ for (int b = 0; b < NB; b++) begin
                if (act[b] == 1 && now >= tend[b]) begin act[b] = 0; sensed(b); end
                if (act[b] == 2 && now >= tend[b]) end_prog(b);
                if (ent[b][0].v || ent[b][1].v) for (int j = 0; j < 2; j++) begin
                    automatic int e = int'(first[b]) ^ j;
                    if (act[b] == 0 && ent[b][e].v && !ent[b][e].ready && now >= ent[b][e].t) begin
                        if (no_sense(b, e)) begin
                            if (ent[b][e].u >= 0) begin /* verilator unroll_disable */ for (int t = 0; t < 64; t++) fwd[(b*2 + e)*64 + t] = ub[ent[b][e].u*64 + t]; end
                            ready(b, e);
                        end else begin
                            act[b] = 1; who[b] = bit'(e); tend[b] = now + longint'(cfg_tr); turn[b] = 0;
                            n_sense <= n_sense + 1;
                        end
                    end
                end
                if (act[b] == 0) turn[b] = 0;   // nobody wanted to read
            end
            if (nun != 0 && hot == 0) begin /* verilator unroll_disable */ for (int u = 0; u < NU; u++) if (un[u].v && !un[u].run && &un[u].got) begin
                automatic int k = blk(un[u].pg), i = idx(un[u].pg), b = un[u].pg & (NB-1);
                automatic bit my = 1;
                /* verilator unroll_disable */ for (int t = 0; t < NU; t++) if (un[t].v && t != u && blk(un[t].pg) == k && un[t].seq < un[u].seq) my = 0;
                if (my && i != 0 && !(st.exists(k) && st[k] == 1 && nxt[k] == i)) close(u, st.exists(k) && st[k] == 2 ? 'h26 : 'h16);
                else if (my && act[b] == 0 && !turn[b] && nprog < int'(cfg_max_prog) && (i != 0 || nerase < int'(cfg_max_erase))) start_prog(b, u);
            end end
            // answers: of equal IDs of a port in order
            for (int p = 0; p < 4; p++) begin
                b_valid[p] <= 1'b0;
                if (wq[p].size() != 0 && still == 0 && $urandom_range(3) != 0) begin
                    automatic int hit = -1;
                    /* verilator unroll_disable */ for (int i = 0; i < wq[p].size() && hit < 0; i++) if (wq[p][i].fin && i < wi[p]) begin
                        hit = i;
                        for (int j = 0; j < i; j++) if (wq[p][j].id[11:0] == wq[p][i].id[11:0]) hit = -1;
                    end
                    if (hit >= 0) begin
                        b_valid[p] <= 1'b1;
                        b_d[p] <= {wq[p][hit].id, wq[p][hit].code != 0 ? 3'd2 : 3'd0, 3'(wq[p][hit].code >> 4), 4'(wq[p][hit].code), wq[p][hit].user};
                        wq[p].delete(hit);
                        wi[p]--;
                    end
                end
            end
            // beats to the host: what the link carries, the ports in turn
            credit = still != 0 ? 0 : (credit + int'(cfg_rate) > 512) ? 512 : credit + int'(cfg_rate);
            begin
                automatic int s = rot;
                for (int i = 0; i < 4; i++) begin
                    automatic int p = (s + i) % 4;
                    for (int k = 0; k < 2; k++) if (cx[p][k] < 0 && q[p].size() != 0 && (k == 0 || cfg_shuffle)) cx[p][k] = q[p].pop_front();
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
            end
        end
endmodule
`default_nettype wire
