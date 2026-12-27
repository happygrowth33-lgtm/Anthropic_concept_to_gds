// dma_beh: what a DMA has to do, without a thought about how a circuit would do it. The bench has to pass with this one, and to find the faults that
// are planted here (FAULT_*), before it judges a circuit.
`default_nettype none
module dma_beh #(
    parameter int PL_LG = 5, BLK_LG = 3
) (
    input  wire               clk, rst_n,
    input  wire               cp_valid,
    output logic              cp_ready,
    input  wire  [75:0]       cp_d,
    input  wire               win_open,
    input  wire  [15:0]       win_close_in,
    input  wire  [7:0]        share,
    input  wire  [15:0]       cfg_t_prog, cfg_t_erase, cfg_t_read,
    input  wire  [7:0]        cfg_open, cfg_erases,
    input  wire  [24:0]       cfg_lo, cfg_hi,
    output logic              dn_valid,
    output logic [7:0]        dn_tag,
    output logic [3:0]        dn_err,
    output logic              er_valid,
    output logic [21:0]       er_page,
    output logic [1:0]        er_lane,
    output logic [3:0]        er_code,
    output logic [3:0]        ar_valid,
    input  wire  [3:0]        ar_ready,
    output logic [3:0][13:0]  ar_id,
    output logic [3:0][35:0]  ar_addr,
    output logic [3:0][7:0]   ar_len,
    output logic [3:0][8:0]   ar_user,
    input  wire  [3:0]        r_valid,
    input  wire  [3:0][13:0]  r_id,
    input  wire  [3:0][511:0] r_data,
    input  wire  [3:0][8:0]   r_user,
    output logic [3:0]        wr_v,
    output logic [3:0][128:0] wr,
    input  wire  [3:0]        wr_fa, wr_fw, b_valid,
    input  wire  [3:0][25:0]  b,
    output logic              hw_valid,
    input  wire               hw_ready,
    output logic [24:0]       hw_addr,
    output logic [2047:0]     hw_data,
    output logic              hr_valid,
    input  wire               hr_ready,
    output logic [24:0]       hr_addr,
    input  wire               hd_valid,
    input  wire  [2047:0]     hd_data
);
    localparam int NC = 4, NJ = 32;
    typedef struct {bit v, win, list, wr, all, err, ref_; bit [7:0] tag; int pg, word, count, next, open, item, sub; bit have;} cmd_t;
    typedef struct {bit v, wr, grp; int c, pg, word, n, w, stage; longint seq; bit [3:0] code; bit [2:0] st;} job_t;
    cmd_t          cm [NC];
    job_t          jb [NJ];
    logic [511:0]  bf [NJ*64];
    logic [2047:0] items [NC];
    int            cp_at, order [$], rq [$];    // commands in order; reads of HBM under way: job, or -1 - command for a word of items
    int            sj [4], sw [4], fa [4], fw [4], ab [4];
    longint        seq;
    logic [2047:0] part [int];                  // words of a group that are not complete
    int            parts [int];
    function automatic int plane(input int pg); return pg & ((1 << PL_LG) - 1); endfunction
    function automatic int blk(input int pg);   return (pg >> (PL_LG + BLK_LG)) << PL_LG | plane(pg); endfunction
    function automatic bit first(input int pg); return ((pg >> PL_LG) & ((1 << BLK_LG) - 1)) == 0; endfunction
    assign cp_ready = rst_n && !cm[cp_at].v;

    task automatic finish(input int j, input bit [3:0] code);        // a page has come to its end
        automatic int c = jb[j].c;
        jb[j].v = 0;
        cm[c].open--;
        if (code != 0) begin
            cm[c].err = 1;
            er_valid <= 1'b1; {er_page, er_lane} <= 24'(jb[j].pg); er_code <= code;
        end
    endtask

    task automatic show();
        for (int c = 0; c < NC; c++) if (cm[c].v) $display("command %0d: next %0d of %0d, open %0d, all %0d", c, cm[c].next, cm[c].count, cm[c].open, cm[c].all);
        /* verilator unroll_disable */ for (int j = 0; j < NJ; j++) if (jb[j].v) $display("  job %0d: page %0d wr %0d st %0d n %0d w %0d code %h", j, jb[j].pg, jb[j].wr, jb[j].st, jb[j].n, jb[j].w, jb[j].code);
        for (int p = 0; p < 4; p++) $display("  lane %0d: job %0d word %0d places %0d %0d", p, sj[p], sw[p], fa[p], fw[p]);
    endtask
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int i = 0; i < NC; i++) cm[i].v = 0;
            /* verilator unroll_disable */ for (int i = 0; i < NJ; i++) jb[i].v = 0;
            for (int p = 0; p < 4; p++) begin sj[p] = -1; fa[p] = 2; fw[p] = 8; ab[p] = 0; end
            cp_at = 0; order.delete(); rq.delete(); seq = 0;
            {dn_valid, er_valid, ar_valid, wr_v, hw_valid, hr_valid} <= '0;
        end else begin
            automatic bit er_free = 1, hr_free = !hr_valid || hr_ready, hw_free = !hw_valid || hw_ready;
            automatic bit [3:0] ar_free = ~ar_valid | ar_ready;
            {dn_valid, er_valid} <= '0;
            if (cp_valid && cp_ready) begin
                cm[cp_at] = '{v: 1, tag: cp_d[75:68], win: cp_d[67], list: cp_d[66], wr: cp_d[65], pg: int'(cp_d[64:41]), word: int'(cp_d[40:16]), count: int'(cp_d[15:0]),
                              next: 0, open: 0, item: 0, sub: 0, have: 0, all: 0, err: 0, ref_: 0};
                order.push_back(cp_at);
                cp_at = (cp_at + 1) % NC;
            end
            // ------------------------------------------------ HBM
            if (hw_valid && hw_ready) hw_valid <= 1'b0;
            if (hr_valid && hr_ready) hr_valid <= 1'b0;
            if (hd_valid) begin
                automatic int j = rq.pop_front();
                if (j < 0) begin items[-1 - j] = hd_data; cm[-1 - j].have = 1; end
                else begin
                    for (int q = 0; q < 4; q++) bf[j*64 + jb[j].w*4 + q] = hd_data[512*q +: 512];
                    jb[j].w++;
                    if (jb[j].w == 16) jb[j].st = 2;
                end
            end
            // ------------------------------------------------ pages of the commands, in order
            if (order.size() != 0) begin
                automatic int c = order[0], j = -1, pg, wd, more = 0;
                automatic bit go = 1, grp = 0;
                /* verilator unroll_disable */ for (int i = 0; i < NJ; i++) if (!jb[i].v && j < 0) j = i;
                pg = cm[c].pg + cm[c].next; wd = cm[c].word + 16 * cm[c].next;
                if (cm[c].next == 0 && cm[c].sub == 0 && cm[c].count != 0 && (cm[c].word < int'(cfg_lo) || cm[c].word + (cm[c].list ? 1 : 16 * cm[c].count) > int'(cfg_hi))) begin
                    go = 0; cm[c].ref_ = 1; cm[c].all = 1; void'(order.pop_front());
                end else if (cm[c].next == cm[c].count) begin go = 0; cm[c].all = 1; void'(order.pop_front()); end
                else if (cm[c].list) begin
                    if (!cm[c].have) begin
                        go = 0;
                        if (cm[c].item == cm[c].next && hr_free) begin
                            hr_free = 0; hr_valid <= 1'b1; hr_addr <= 25'(cm[c].word + cm[c].next / 32); rq.push_back(-1 - c); cm[c].item += 32;
                        end
                    end else begin
                        automatic logic [63:0] it = items[c][64*(cm[c].next % 32) +: 64];
                        if (&it) begin go = 0; cm[c].all = 1; void'(order.pop_front()); end
                        else begin
                            grp = it[31]; more = int'(it[30:24]);
                            pg = int'({it[21:0], it[23:22]}) + cm[c].sub; wd = int'(it[56:32]) + (grp ? 64 * (cm[c].sub / 4) : 16 * cm[c].sub);
                            if (grp) more = 4 * more + 3;
                            if (cm[c].sub == 0 && (int'(it[56:32]) < int'(cfg_lo) || int'(it[56:32]) + 16 * (more + 1) > int'(cfg_hi) || (grp && (cm[c].wr || it[23:22] != 0)))) begin
                                go = 0;
                                if (!er_valid && er_free) begin
                                    er_free = 0; er_valid <= 1'b1; {er_page, er_lane} <= 24'(pg); er_code <= 4'hF; cm[c].err = 1;
                                    cm[c].next++;
                                    if (cm[c].next % 32 == 0) cm[c].have = 0;
                                end
                            end
                        end
                    end
                end
                if (go && j >= 0) begin
                    jb[j] = '{v: 1, wr: cm[c].wr, grp: grp, c: c, pg: pg, word: wd, n: 0, w: 0, stage: 0, seq: seq, code: 0, st: 0};
                    seq++; cm[c].open++;
                    if (cm[c].sub == more) begin
                        cm[c].sub = 0; cm[c].next++;
                        if (cm[c].next % 32 == 0) cm[c].have = 0;
                    end else cm[c].sub++;
                end
            end
            begin
                automatic bit told = 0;
                for (int c = 0; c < NC; c++) if (cm[c].v && cm[c].all && cm[c].open == 0 && !told) begin
                    told = 1; dn_valid <= 1'b1; dn_tag <= cm[c].tag; dn_err <= cm[c].ref_ ? 4'd2 : 4'(cm[c].err); cm[c].v = 0;
                end
            end
            // ------------------------------------------------ a page
            for (int p = 0; p < 4; p++) begin
                if (ar_valid[p] && ar_ready[p]) ar_valid[p] <= 1'b0;
                wr_v[p] <= 1'b0;
                if (wr_fa[p]) fa[p]++;
                if (wr_fw[p]) fw[p] += 4;
                if (r_valid[p]) begin
                    automatic int j = int'(r_id[p][10:6]);
                    bf[j*64 + jb[j].n] = r_data[p];
                    if (r_user[p][5:2] inside {4'h0, 4'h5}) ;
                    else if (jb[j].code == 0 || jb[j].code == 6) begin jb[j].code = r_user[p][5:2]; jb[j].stage = int'(r_user[p][8:6]); end
                    jb[j].n++;
                    if (jb[j].n == 64) begin
                        jb[j].n = 0; jb[j].w = 0;
                        if (jb[j].code == 0) jb[j].st = 2;
                        else if (jb[j].code == 6) jb[j].st = 0;
                        else if (jb[j].code inside {4'h2, 4'h9, 4'hA}) begin jb[j].st = 5; jb[j].stage = 0; end
                        else begin jb[j].st = jb[j].grp ? 2 : 6; end
                    end
                end
                if (b_valid[p]) begin
                    automatic int j = int'(b[p][16:12]);
                    if (b[p][5:2] == 0)                          begin jb[j].code = 0; jb[j].st = 7; end
                    else if (b[p][5:2] inside {4'h4, 4'h9})      jb[j].st = 5;
                    else begin jb[j].code = b[p][5:2]; jb[j].st = 6; end
                end
                // words to the link end: an address, then 256 words
                if (sj[p] >= 0) begin
                    automatic int j = sj[p];
                    if (sw[p] == 0) begin
                        if (fa[p] > 0) begin fa[p]--; wr_v[p] <= 1'b1; wr[p] <= {1'b1, 61'd0, 14'(j), 24'(jb[j].pg), 12'd0, 8'd63, 9'd0}; sw[p]++; end
                    end else if (fw[p] > 0) begin
                        fw[p]--; wr_v[p] <= 1'b1; wr[p] <= {1'b0, bf[j*64 + (sw[p]-1)/4][128*((sw[p]-1)%4) +: 128]};
                        sw[p]++;
                        if (sw[p] == 257) begin sj[p] = -1; end
                    end
                end
            end
            /* verilator unroll_disable */ for (int j = 0; j < NJ; j++) if (jb[j].v) begin
                automatic int p = jb[j].pg & 3, same = 0;
                automatic bit mine = 1;
                /* verilator unroll_disable */ for (int i = 0; i < NJ; i++) if (i != j && jb[i].v && plane(jb[i].pg) == plane(jb[j].pg)) begin
                    if (!jb[i].wr && jb[i].st == 1) same++;
                    if (jb[i].wr && jb[i].seq < jb[j].seq) mine = 0;
                end
                case (jb[j].st)
                    0: if (!jb[j].wr) begin
                        if (same < 2 && ar_free[p]) begin
                            ar_free[p] = 0;
                            ar_valid[p] <= 1'b1; ar_id[p] <= {3'd0, 5'(j), 6'd0}; ar_addr[p] <= {24'(jb[j].pg), 12'd0}; ar_len[p] <= 8'd63; ar_user[p] <= {3'(jb[j].stage), 3'd0, 1'b1, 2'b00};
                            jb[j].st = 1; jb[j].code = 0; jb[j].n = 0;
                        end
                    end else if (hr_free) begin
                        hr_free = 0; hr_valid <= 1'b1; hr_addr <= 25'(jb[j].word + jb[j].n); rq.push_back(j); jb[j].n++;
                        if (jb[j].n == 16) jb[j].st = 1;
                    end
                    1: ;
                    2: if (!jb[j].wr) begin
                        if (hw_free) begin
                            // a group page has a quarter of each word: the others wait in a word of the bench, see part
                            if (jb[j].grp) begin
                                part[jb[j].word + jb[j].w][512*p +: 512] = bf[j*64 + jb[j].w];
                                parts[jb[j].word + jb[j].w] = parts.exists(jb[j].word + jb[j].w) ? parts[jb[j].word + jb[j].w] + 1 : 1;
                                if (parts[jb[j].word + jb[j].w] == 4) begin
                                    hw_free = 0; hw_valid <= 1'b1; hw_addr <= 25'(jb[j].word + jb[j].w); hw_data <= part[jb[j].word + jb[j].w];
                                    parts.delete(jb[j].word + jb[j].w); part.delete(jb[j].word + jb[j].w);
                                end
                            end else begin
                                hw_free = 0; hw_valid <= 1'b1; hw_addr <= 25'(jb[j].word + jb[j].w);
                                for (int q = 0; q < 4; q++) hw_data[512*q +: 512] <= bf[j*64 + jb[j].w*4 + q];
                            end
                            jb[j].w++;
                            if (jb[j].w == (jb[j].grp ? 64 : 16)) jb[j].st = 7;
                        end
                    end else if (mine && sj[p] < 0 && (!cm[jb[j].c].win || (win_open && int'(win_close_in) > int'(cfg_t_prog) + (first(jb[j].pg) ? int'(cfg_t_erase) : 0)))) begin
                        sj[p] = j; sw[p] = 0; jb[j].st = 3;
                    end
                    5: begin jb[j].n++; if (jb[j].n > 700) begin jb[j].n = 0; jb[j].st = jb[j].wr ? 2 : 0; end end
                    6: if (er_free) begin er_free = 0; finish(j, jb[j].code); end
                    7: if (jb[j].code != 0 && !jb[j].wr) begin if (er_free && hw_free) begin er_free = 0; finish(j, jb[j].code); end end
                       else if (hw_free || jb[j].wr) finish(j, 0);      // its last word has been taken
                    default: ;
                endcase
            end
        end
endmodule
`default_nettype wire
