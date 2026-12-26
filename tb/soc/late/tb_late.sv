// tb_late: the expert engine of one stack whose flash channels are late now and then.
//
// The bench does what flash, HBM, the store of the down results and the attention part do. It makes channels late as late.hex says and writes
// down what happens at the borders of the blocks (events.txt). It judges nothing itself: test_time.py and test_sums.py hold the events and the
// sums against the written rules, so nothing here depends on how the circuit deals with a late channel.
//
//   late.hex   a record a line: {kind 4, channel 4, what 24, cycles 32}; those of one channel one after the other, the end is a record of zeros
//     kind 1   when the channel has passed `what` parts since the reset, its link stays silent for so many cycles (all ones: for good)
//     kind 2   the page `what` = {page of the lane, lane} takes so many cycles longer in the flash: a page that the base die reads again
//   events.txt
//     C t                        first choice of a layer          O t q e res tok last row part0 part1 s   a lot is opened
//     E t ch                     a part has passed the stage      T t ch part kind q tok last              a channel takes tokens
//     S t ch tile tag grp units x tok    a group starts in a tile F t q  a lot is free again               L t  the layer is over
//     B t ch ahead part          a channel has put a group into the ring although it was too far ahead        N t ch part why   it stands still without a reason
//
// B and N come from the written rule of the bound (cfg_bound, 0 = none): while the experts of a part's layer run, a channel stores the part only if it is fewer than
// cfg_bound parts ahead of the slowest channel of the stack; nothing else ever waits because of it. The bench counts for itself, with full numbers of the layers.
`default_nettype none
/* verilator lint_off SYNCASYNCNET */             // the bench writes nothing down during a reset
module tb_late import eng_pkg::*; #(
    parameter int NCH = 2, parameter int ROWS = 4, parameter int BANK_LG = 5, parameter int SLOT_LG = 6, parameter int XA_W = 9, parameter int PART_LG = 5,
    parameter int HA_W = 13, parameter int HAD_W = 15, parameter int FIFO_LG = 7, parameter int BUF_LG = 3, parameter int MEM_LG = 20,
    parameter int STORE_LG = PS_W
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 load,
    input  wire                 start,
    input  wire  [E_W:0]        cfg_nf, cfg_nr,
    input  wire  [G_W-1:0]      cfg_first,
    input  wire  [K_W-1:0]      cfg_ktop,
    input  wire                 cfg_s32,
    input  wire  [1:0][5:0]     cfg_grps,
    input  wire  [1:0][6:0]     cfg_units,
    input  wire  [1:0][5:0]     cfg_pad,
    input  wire  [1:0][15:0]    cfg_pages,
    input  wire  [5:0]          cfg_exp_i, cfg_exp_o, cfg_exp_d,
    input  wire  [31:0]         cfg_ring,
    input  wire  [HM_W-1:0]     cfg_rwords, cfg_rdown,
    input  wire  [1:0][NQ-1:0]  cfg_qmask,
    input  wire  [1:0][NS-1:0]  cfg_smask,
    input  wire  [1:0]          cfg_lead,
    input  wire  [7:0]          cfg_bound,      // the new circuit's setting; today's circuit has none
    input  wire  [7:0]          cfg_fault,
    input  wire  [9:0]          cfg_copy,       // copies from flash to HBM: orders per 1,024 cycles and channel, up to six under way
    input  wire  [21:0]         cfg_span,       // from the first so many pages of each lane
    input  wire  [23:0]         cfg_bad,        // page of the image that is lost for good, all ones: none
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,
    input  wire  [NS-1:0][XB_W-1:0] cfg_sa,
    input  wire  [15:0]         cfg_tr, cfg_lat,
    input  wire  [9:0]          cfg_rate, cfg_retry_pm, cfg_stall_pm, cfg_hrate, cfg_hlat, cfg_hstop, cfg_wstop,
    input  wire  [7:0]          cfg_rest,
    input  wire  [31:0]         cfg_seed,
    input  wire  [31:0]         cfg_layers, cfg_tokens, cfg_lines, cfg_att, cfg_due,
    input  wire  [1:0][LN_W:0]  cfg_part,
    output logic                ready,
    output logic [31:0]         cycles, n_done, n_sum, n_hbf, n_hw, n_hr, n_live, n_back,
    output logic [NCH-1:0][31:0] c_words,       // per channel: words from the flash
    output logic [NCH-1:0][31:0] c_ring,        // words that went into the ring
    output logic [NCH-1:0][31:0] c_dry,         // cycles in which the stage had a use for a word and there was none
    output logic [NCH-1:0][31:0] c_gap,         // the longest time without one, since the last start
    output logic [NCH-1:0][31:0] c_part,        // parts passed
    output logic [31:0]         m_ahead,        // most parts that a channel was in front of the slowest one, since the last start
    output logic [31:0]         m_rows,
    output logic [31:0]         lost,           // pages that a reader has given up
    output logic [NCH-1:0][31:0] n_copy, x_copy, d_copy,    // words of copies that have come, wrong ones among them, words still under way
    output logic [NCH-1:0][7:0] viol,
    output logic [63:0]         trace           // check sum over every output of the engine in every cycle, to compare two circuits
);
    logic ly_valid, ly_ready, xw_valid, c_valid, c_ready, c_last, layer_done;
    logic [PG_W-1:0] ly_page;
    logic [HM_W-1:0] ly_res;
    logic [TOK_W-1:0] xw_token, c_token;
    logic [LN_W-1:0] xw_line;
    logic [3:0][71:0] xw_data;
    logic [K_W-1:0] c_slot;
    logic [G_W-1:0] c_expert;
    logic [15:0] c_gate;
    logic [NCH-1:0][3:0] ar_valid, ar_ready, r_valid, r_ready, ev_fatal, ev_refresh;
    logic [NCH-1:0][3:0][13:0] ar_id, r_id;
    logic [NCH-1:0][3:0][35:0] ar_addr;
    logic [NCH-1:0][3:0][7:0] ar_len;
    logic [NCH-1:0][3:0][8:0] ar_user, r_user;
    logic [NCH-1:0][3:0][511:0] r_data;
    logic [NCH-1:0] hw_valid, hw_ready, hr_valid, hr_ready, hd_valid, pw_valid, pw_ready, pr_valid, pr_ready, pd_valid, o_valid, o_ready, o_last;
    logic [NCH-1:0][HAD_W-1:0] hw_addr, hr_addr;
    logic [NCH-1:0][2047:0] hw_data, hd_data;
    logic [NCH-1:0][PS_W-1:0] pw_addr, pr_addr;
    logic [NCH-1:0][511:0] pw_data, pd_data;
    logic [NCH-1:0][TOK_W-1:0] o_token;
    logic [NCH-1:0][GD_W+1:0] o_index;
    logic [NCH-1:0][7:0][31:0] o_data;
    logic [NCH-1:0][1:0] ev_tile;
    expert_engine #(.NCH(NCH), .ROWS(ROWS), .BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .HAD_W(HAD_W), .BUF_LG(BUF_LG)) dut (
        .cfg_ring(cfg_ring[HA_W:0]),
`include "new_ports.svh"
        .*);

`ifdef FAULTS
    always_comb fault_pkg::sel = cfg_fault;     // a copy of the circuits with planted faults: which one is switched on, see mutate.py
`endif
    string dir;
    initial if (!$value$plusargs("work=%s", dir)) dir = ".";
    int fe, fd;                                 // events.txt, sums.txt
    initial begin
        fe = $fopen({dir, "/events.txt"}, "w");
        fd = $fopen({dir, "/sums.txt"}, "w");
    end
    always @(negedge rst_n) begin               // a run that was cut off leaves nothing behind
        $fclose(fe);
        $fclose(fd);
        fe = $fopen({dir, "/events.txt"}, "w");
        fd = $fopen({dir, "/sums.txt"}, "w");
    end
    final begin
        $fclose(fe);
        $fclose(fd);
    end
    logic [31:0] rnd;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) rnd <= cfg_seed;
        else        rnd <= rnd * 32'd69069 + 32'd1;
    function automatic logic [31:0] dice(input int salt);
        return (rnd ^ 32'(salt * 32'h9E3779B1)) * 32'h85EBCA77;
    endfunction
    function automatic logic rest(input int salt);
        automatic logic [31:0] h = dice(salt);
        return h[31:24] < cfg_rest;
    endfunction

    // ------------------------------------------------------------- what goes wrong
    localparam int NL = 1024;
    logic [63:0] late [NL];
    always @(negedge rst_n) begin
        for (int i = 0; i < NL; i++) late[i] = '0;
        $readmemh({dir, "/late.hex"}, late);
    end

    logic [NCH-1:0][31:0] hw, hr;
    logic [NCH-1:0][1:0][31:0] rows;
    logic [NCH-1:0]       ev_part;
    logic [31:0]          lowest;               // parts that all channels have passed
    always_comb begin
        lowest = '1;
        for (int i = 0; i < NCH; i++) if (c_part[i] < lowest) lowest = c_part[i];
    end
    for (genvar i = 0; i < NCH; i++) begin : ch
        logic [3:0][35:0] ara;                  // all channels lie one after the other in the image
        logic [3:0]       m_valid;
        logic             silent;               // the link of this channel says nothing
        always_comb for (int p = 0; p < 4; p++) ara[p] = ar_addr[i][p] + (36'(i) << (MEM_LG - $clog2(NCH) + 6));
        hbf_ch_model #(.BANK_LG(BANK_LG+2), .MEM_LG(MEM_LG)) u_hbf (
            .clk, .rst_n, .cfg_tr, .cfg_tr_blk(16'd0), .cfg_tr_wl(16'd0), .cfg_lat, .cfg_rate, .cfg_shuffle(1'b1), .cfg_retry_pm, .cfg_cecc_pm(10'd0),
            .cfg_stall_pm, .cfg_bad_page(cfg_bad), .cfg_use_mem(1'b1),
            .ar_valid(ar_valid[i]), .ar_ready(ar_ready[i]), .ar_id(ar_id[i]), .ar_addr(ara), .ar_len(ar_len[i]), .ar_user(ar_user[i]),
            .r_valid(m_valid), .r_ready(r_ready[i] & {4{!silent}}), .r_id(r_id[i]), .r_data(r_data[i]), .r_user(r_user[i]), .viol(viol[i]), .senses(), .opens(), .sense_ns());
        assign r_valid[i] = m_valid & {4{!silent}};
        // Two readers of late.hex. The records of this channel are found one a cycle, the others are passed over.
        int          at1, at2;
        logic [32:0] still;                     // cycles that are left; the top bit: for good
        assign silent = still != '0;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                at1   <= 0;
                still <= '0;
            end else begin
                if (still != '0 && !still[32]) still <= still - 1'b1;
                if (late[at1][63:60] != 4'd0)
                    if (late[at1][63:60] != 4'd1 || late[at1][59:56] != 4'(i)) at1 <= at1 + 1;
                    else if (!silent && c_part[i] >= 32'(late[at1][55:32])) begin
                        still <= late[at1][31:0] == '1 ? '1 : {1'b0, late[at1][31:0]};
                        at1   <= at1 + 1;
                        $fdisplay(fe, "H %0d %0d %0d %0d", cycles, i, late[at1][55:32], late[at1][31:0]);
                    end
            end
        // Away from the clock edge: the model works on its variables at the edge.
        always @(negedge clk)
            if (!rst_n) at2 = 0;
            else if (late[at2][63:60] != 4'd0)
                if (late[at2][63:60] != 4'd2 || late[at2][59:56] != 4'(i)) at2++;
                else begin
                    automatic logic [23:0] pg = 24'(late[at2][55:32] + (24'(i) << (MEM_LG - $clog2(NCH) - 6)));
                    automatic int          b  = int'(pg[BANK_LG+1:0]);
                    if (u_hbf.busy[b] && u_hbf.ent[b][u_hbf.who[b]].page == pg) begin
                        u_hbf.tend[b] = u_hbf.tend[b] + longint'(late[at2][31:0]);
                        $fdisplay(fe, "W %0d %0d %0d %0d", cycles, i, late[at2][55:32], late[at2][31:0]);
                        at2++;
                    end
                end

        logic       w_rdy;
        logic [8:0] w_stop;                     // so long no writes
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)            w_stop <= '0;
            else if (w_stop != '0) w_stop <= w_stop - 1'b1;
            else begin
                automatic logic [31:0] h = dice(100 + i);
                if (h[31:22] < cfg_wstop) w_stop <= h[21:13];
            end
        assign hw_ready[i] = w_rdy && w_stop == '0;
        hbm_model #(.A_W(HAD_W)) u_hbm (
            .clk, .rst_n, .cfg_rate(cfg_hrate), .cfg_lat(cfg_hlat), .cfg_stop_pm(cfg_hstop), .w_valid(hw_valid[i] && w_stop == '0), .w_ready(w_rdy), .w_addr(hw_addr[i]), .w_data(hw_data[i]),
            .r_valid(hr_valid[i]), .r_ready(hr_ready[i]), .r_addr(hr_addr[i]), .d_valid(hd_valid[i]), .d_data(hd_data[i]), .n_w(hw[i]), .n_r(hr[i]));
        always @(posedge load) begin
            $readmemh({dir, "/flash.hex"}, u_hbf.mem);
            $readmemh($sformatf("%s/hbm%0d.hex", dir, i), u_hbm.mem);
        end
        // store of the down results
        localparam int LAT = 6;
        logic [511:0]          mem [1 << STORE_LG];
        logic [LAT-1:0]        v;
        logic [LAT-1:0][511:0] d;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                v <= '0;
                {pw_ready[i], pr_ready[i], o_ready[i]} <= '0;
            end else begin
                v           <= {v[LAT-2:0], pr_valid[i] && pr_ready[i]};
                pw_ready[i] <= !rest(4*i + 1);
                pr_ready[i] <= !rest(4*i + 2);
                o_ready[i]  <= !rest(4*i + 3);
            end
        always_ff @(posedge clk) begin
            if (pw_valid[i] && pw_ready[i]) mem[pw_addr[i][STORE_LG-1:0]] <= pw_data[i];
            d <= {d[LAT-2:0], pw_valid[i] && pw_ready[i] && pw_addr[i] == pr_addr[i] ? pw_data[i] : mem[pr_addr[i][STORE_LG-1:0]]};
        end
        assign pd_valid[i] = v[LAT-1];
        assign pd_data[i]  = d[LAT-1];

        // Copies beside the weights. Orders as chan_dma gives them (npu_mid_copy.sv) go up the strip, and what comes back at the HBM end is held against the flash.
        logic [2:0]   k_k;
        logic [127:0] k_d;
        logic [24:0]  k_q [$];                  // orders under way: {groups - 1, page}
        int           k_at;                     // words of the first one that have come
        always @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                k_k <= '0;
                k_q.delete();
                k_at = 0;
                {n_copy[i], x_copy[i], d_copy[i]} <= '0;
            end else if (cfg_copy != '0 || k_q.size() != 0 || k_k != '0) begin
                automatic logic [31:0] h = dice(200 + i);
                automatic int          due = 0;
                if (dut.ch[i].u_ch.u_strip.fw_valid) begin
                    n_copy[i] <= n_copy[i] + 1;
                    if (k_q.size() == 0) x_copy[i] <= x_copy[i] + 1;
                    else begin
                        automatic logic [21:0] pg = 22'(k_q[0][21:0] + 22'(k_at / 64));
                        automatic logic        ok = 1'b1;
                        for (int p = 0; p < 4; p++) ok &= hw_data[i][512*p +: 512] == u_hbf.mem[MEM_LG'({pg, 2'(p), 6'(k_at % 64)}) + MEM_LG'(i << (MEM_LG - $clog2(NCH)))];
                        x_copy[i] <= x_copy[i] + 32'(!ok);
                        k_at++;
                        if (k_at == 64 * (int'(k_q[0][24:22]) + 1)) begin
                            void'(k_q.pop_front());
                            k_at = 0;
                        end
                    end
                end
                if (dut.ch[i].u_ch.u_strip.cu_ready) k_k <= '0;
                if ((k_k == '0 || dut.ch[i].u_ch.u_strip.cu_ready) && h[31:22] < cfg_copy && k_q.size() < 6) begin
                    k_k <= 3'd2;
                    k_d <= 128'({1'b0, h[1:0], 22'(h[21:2] % 20'(cfg_span))});
                    k_q.push_back({1'b0, h[1:0], 22'(h[21:2] % 20'(cfg_span))});
                end
                foreach (k_q[j]) due += 64 * (int'(k_q[j][24:22]) + 1);
                d_copy[i] <= 32'(due - k_at);
            end
        always @(negedge clk) if (cfg_copy != '0) begin                 // eng_channel has no wires for copies, these pins stand open there
            force dut.ch[i].u_ch.u_strip.cu_k = k_k;
            force dut.ch[i].u_ch.u_strip.cu_d = k_d;
        end
        // --------------------------------------------------------- what this channel does
        assign rows[i]    = {32'(2*ROWS) - 32'(dut.ch[i].u_ch.u_strip.u_b.u_res.free), 32'(2*ROWS) - 32'(dut.ch[i].u_ch.u_strip.u_a.u_res.free)};
        assign ev_part[i] = dut.ch[i].u_ch.u_strip.u_mid.ev_part;
        logic [31:0] dry;
        logic        want;                      // the stage is in the middle of a part and there is no word
        assign want = 3'(dut.ch[i].u_ch.u_strip.u_mid.u_stage.ss) >= 3'd2 && !dut.ch[i].u_ch.u_strip.u_mid.i_valid;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {c_words[i], c_ring[i], c_dry[i], c_gap[i], c_part[i], dry} <= '0;
            else begin
                c_words[i] <= c_words[i] + 32'($countones(r_valid[i] & r_ready[i]));
                c_ring[i]  <= c_ring[i] + 32'(dut.ch[i].u_ch.u_strip.u_mid.u_stage.hw_load);
                c_part[i]  <= c_part[i] + 32'(ev_part[i]);
                c_dry[i]   <= c_dry[i] + 32'(want);
                dry        <= want ? dry + 1 : '0;
                c_gap[i]   <= start ? '0 : dry > c_gap[i] ? dry : c_gap[i];
            end
        // The bound. head: the part at the head of the stream; works: the layer of the last tokens that came to this channel, a few cycles ago.
        logic [5:0][31:0] works;
        logic [31:0]      head, h_lay, ahead, idle;
        logic [2:0]       ss, ss_q;
        logic             toks, nil, more, room, free, same, held;
        assign head  = c_part[i];
        assign h_lay = head / (32'(cfg_nf) * 2);
        assign ahead = head - lowest;
        assign ss    = 3'(dut.ch[i].u_ch.u_strip.u_mid.u_stage.ss);
        assign room  = dut.ch[i].u_ch.u_strip.u_mid.u_stage.ring_room;
        assign toks  = dut.ch[i].u_ch.u_strip.u_mid.u_stage.s_rdy;
        assign nil   = dut.ch[i].u_ch.u_strip.u_mid.u_stage.s_nil;
        assign more  = dut.ch[i].u_ch.u_strip.u_mid.u_stage.s_more;
        assign free  = dut.ch[i].u_ch.u_strip.u_mid.u_stage.y_room[0] && dut.ch[i].u_ch.u_strip.u_mid.u_stage.ts[0] == '0;     // tile A takes a group
        assign same  = works[0] != '1 && h_lay[1:0] == works[0][1:0];                                                       // as far as two bits can tell
        // it stands before a group and nothing in the rule holds it: no tokens, room in the ring, not too far ahead; or tokens and a free tile; or nobody wants the part
        assign held  = ss == 3'd1 && (toks ? nil || (free && (!more || room)) : room && (cfg_bound == '0 || !same || ahead < 32'(cfg_bound)));
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                works <= '1;
                idle  <= '0;
                ss_q  <= '0;
            end else begin
                ss_q  <= ss;
                works <= {works[5], works[5:1]};
                if (dut.ch[i].u_ch.u_strip.u_mid.tk_valid && dut.ch[i].u_ch.u_strip.u_mid.tk_ready) works[5] <= 32'(dut.ch[i].u_ch.u_strip.u_mid.tk.part) / (32'(cfg_nf) * 2);
                idle  <= held ? idle + 1 : '0;
                if (idle == 32'(4 * NCH + 24)) $fdisplay(fe, "N %0d %0d %0d %0d", cycles, i, head, toks);
                if (ss == 3'd3 && ss_q == 3'd1 && cfg_bound != '0 && works[0] == h_lay && works[5] == h_lay && ahead >= 32'(cfg_bound)) $fdisplay(fe, "B %0d %0d %0d %0d", cycles, i, ahead, head);
            end
        always_ff @(posedge clk) if (rst_n) begin
            if (ev_part[i]) $fdisplay(fe, "E %0d %0d", cycles, i);
            if (dut.ch[i].u_ch.u_strip.u_mid.tk_valid && dut.ch[i].u_ch.u_strip.u_mid.tk_ready)
                $fdisplay(fe, "T %0d %0d %0d %0d %0d %0d %0d", cycles, i, dut.ch[i].u_ch.u_strip.u_mid.tk.part, dut.ch[i].u_ch.u_strip.u_mid.tk.kind, dut.ch[i].u_ch.u_strip.u_mid.tk.q,
                          dut.ch[i].u_ch.u_strip.u_mid.tk.tok, dut.ch[i].u_ch.u_strip.u_mid.tk.last);
            for (int k = 0; k < 2; k++) if (dut.ch[i].u_ch.u_strip.u_mid.sg_valid[k] && dut.ch[i].u_ch.u_strip.u_mid.sg_ready[k])
                $fdisplay(fe, "S %0d %0d %0d %0d %0d %0d %0d %0d", cycles, i, k, dut.ch[i].u_ch.u_strip.u_mid.sg_tag[k], dut.ch[i].u_ch.u_strip.u_mid.sg_grp[k], dut.ch[i].u_ch.u_strip.u_mid.sg_units[k],
                          dut.ch[i].u_ch.u_strip.u_mid.sg_x[k], dut.ch[i].u_ch.u_strip.u_mid.sg_tok[k]);
        end
`ifndef SYNTHESIS
        a_takes: assert property (@(posedge clk) disable iff (!rst_n) r_valid[i] != '0 |-> &r_ready[i]);   // so silence may begin at any moment
`endif
    end

    function automatic logic [63:0] fold(input logic [2047:0] v);
        fold = '0;
        for (int i = 0; i < 32; i++) fold = {fold[56:0], fold[63:57]} ^ v[64*i +: 64];
    endfunction
    function automatic logic [63:0] turn(input logic [63:0] v);
        turn = {v[50:0], v[63:51]};
    endfunction
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) trace <= '1;
        else if (STORE_LG == PS_W) begin        // data that are not valid may be anything
            automatic logic [63:0] h = trace ^ fold(2048'({ly_ready, c_ready, layer_done, ar_valid, hw_valid, hr_valid, pw_valid, pr_valid, o_valid, ev_fatal, ev_refresh, ev_tile}));
            for (int i = 0; i < NCH; i++) begin
                for (int p = 0; p < 4; p++) if (ar_valid[i][p]) h = turn(h) ^ fold(2048'({ar_id[i][p], ar_addr[i][p], ar_len[i][p], ar_user[i][p]}));
                if (hw_valid[i]) h = turn(h) ^ fold(hw_data[i]) ^ 64'(hw_addr[i]);
                if (hr_valid[i]) h = turn(h) ^ 64'(hr_addr[i]);
                if (pw_valid[i]) h = turn(h) ^ fold(2048'(pw_data[i])) ^ 64'(pw_addr[i]);
                if (pr_valid[i]) h = turn(h) ^ 64'(pr_addr[i]);
                if (o_valid[i])  h = turn(h) ^ fold(2048'(o_data[i])) ^ 64'({o_token[i], o_index[i], o_last[i]});
            end
            trace <= h * 64'h9E37_79B9_7F4A_7C15;
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {m_ahead, m_rows, lost} <= '0;
        else begin
            automatic logic [31:0] lo = '1, hi = '0, m = m_rows;
            for (int i = 0; i < NCH; i++) begin
                if (c_part[i] < lo) lo = c_part[i];
                if (c_part[i] > hi) hi = c_part[i];
                for (int k = 0; k < 2; k++) if (rows[i][k] > m) m = rows[i][k];
            end
            lost    <= lost + 32'($countones(ev_fatal));
            m_rows  <= m;
            m_ahead <= start ? '0 : hi - lo > m_ahead ? hi - lo : m_ahead;
        end

    always @(posedge start) if (cfg_part != '0) begin      // the dispatcher has its own, the other is for the checks
        force dut.cfg_lines        = cfg_part;
        force dut.u_disp.cfg_lines = cfg_part;
    end

    // ------------------------------------------------- the attention part
    logic [287:0] xs [1 << 16];                 // token after token
    logic [31:0]  cs [1 << 13];                 // {gate, expert}
    int           ly, at, wait_for;
    enum logic [1:0] {IDLE, PAUSE, ACT, PICK} st;
    logic         busy, started, start_q, go;   // busy: the layer's lists are not free again
    assign go = start && !start_q;
    always @(posedge start) begin
        $readmemh({dir, "/x.hex"}, xs);
        $readmemh({dir, "/c.hex"}, cs);
    end
    assign ly_valid = rst_n && ly < int'(cfg_layers);
    assign ly_page  = PG_W'(ly * int'(cfg_nf) * (int'(cfg_pages[0]) + int'(cfg_pages[1])));
    assign ly_res   = HM_W'((1 << HA_W) + ly * int'(cfg_nr) * int'(cfg_rwords));
    assign xw_valid = st == ACT;
    assign xw_token = TOK_W'(at / int'(cfg_lines));
    assign xw_line  = LN_W'(at % int'(cfg_lines));
    assign xw_data  = xs[at];
    assign c_token  = TOK_W'(at / (int'(cfg_ktop) + 1));
    assign c_slot   = K_W'(at % (int'(cfg_ktop) + 1));
    assign {c_gate, c_expert} = {cs[at][31:16], cs[at][G_W-1:0]};
    assign c_last   = at == int'(cfg_tokens) * (int'(cfg_ktop) + 1) - 1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st <= IDLE; ly <= 0; at <= 0; wait_for <= 0; busy <= 1'b0; started <= 1'b0; ready <= 1'b0; c_valid <= 1'b0; start_q <= 1'b0;
            {cycles, n_done, n_sum, n_hbf, n_live, n_back} <= '0;
        end else begin
            automatic int k = 0, s = 0, e = 0, a = 0, b = 0;
            cycles  <= cycles + 1;
            start_q <= start;
            if (ly_valid && ly_ready) ly <= ly + 1;
            if (c_ready) c_valid <= 1'b0;
            case (st)
                IDLE:  if (go) begin st <= PAUSE; wait_for <= int'(cfg_att); end
                PAUSE: begin at <= 0; wait_for <= wait_for - 1; if (wait_for <= 0) st <= ACT; end
                ACT:   begin
                           at <= at + 1;
                           if (at == int'(cfg_tokens) * int'(cfg_lines) - 1) begin at <= 0; st <= PICK; c_valid <= 1'b1; $fdisplay(fe, "C %0d", cycles); end
                       end
                default: if (c_valid && c_ready) begin
                           if (c_last) st <= IDLE;
                           else begin at <= at + 1; c_valid <= !rest(3); end
                       end else c_valid <= c_valid || !rest(3);
            endcase
            for (int i = 0; i < NCH; i++) begin
                k += $countones(r_valid[i] & r_ready[i]);
                a += int'(ev_tile[i][0]);
                b += int'(ev_tile[i][1]);
                if (o_valid[i] && o_ready[i]) begin
                    if (STORE_LG == PS_W) $fdisplay(fd, "%0d %0d %0d %0d %064h", i, o_token[i], o_index[i], o_last[i], o_data[i]);
                    s++;
                    e += int'(o_last[i]);
                end
            end
            n_hbf  <= n_hbf + k;
            n_live <= n_live + a;
            n_back <= n_back + b;
            n_sum  <= n_sum + s;
            n_done <= go ? '0 : n_done + e;
            if (go)              {busy, started} <= 2'b11;
            else if (layer_done) busy <= 1'b0;
            if (go) ready <= 1'b0;              // a layer without any sum ends with layer_done alone
            else if (!ready && started && !busy && n_done + e == cfg_due) begin
                ready <= 1'b1;
                $fflush(fd);
                $fflush(fe);
            end
        end
    always_ff @(posedge clk) if (rst_n) begin
        if (dut.u_disp.u_dispatch.op_valid)
            $fdisplay(fe, "O %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d", cycles, dut.u_disp.u_dispatch.op_q, dut.u_disp.u_dispatch.op_e, dut.u_disp.u_dispatch.op_res, dut.u_disp.u_dispatch.op_tok,
                      dut.u_disp.u_dispatch.op_last, dut.u_disp.u_dispatch.op_row, dut.u_disp.u_dispatch.op_part[0], dut.u_disp.u_dispatch.op_part[1], dut.u_disp.u_dispatch.op_s);
        if (dut.u_disp.u_dispatch.rt_done) $fdisplay(fe, "F %0d %0d", cycles, dut.u_disp.u_dispatch.rt_q);
        if (layer_done) $fdisplay(fe, "L %0d", cycles);
    end
    always_comb begin
        n_hw = '0; n_hr = '0;
        for (int i = 0; i < NCH; i++) begin n_hw += hw[i]; n_hr += hr[i]; end
    end
endmodule
`default_nettype wire
