// The whole engine with a flash and an HBM model per channel. The bench only does what the attention
// part of the NPU would do: a time after the last sum of a layer it writes the activations of the next one and
// sends its choices. Both come from files that the test writes after it has read the sums of the layer before.
`default_nettype none
module tb_engine import eng_pkg::*; #(
    parameter int NCH = 2, parameter int ROWS = 4, parameter int BANK_LG = 5, parameter int SLOT_LG = 6, parameter int XA_W = 9, parameter int PART_LG = 5,
    parameter int HA_W = 13, parameter int HAD_W = 15, parameter int FIFO_LG = 7, parameter int BUF_LG = 3, parameter int MEM_LG = 20,
    parameter int STORE_LG = PS_W,              // words of the store that are kept; fewer if nobody looks at the sums
    parameter int LY_GAP = 0                    // pages of a lane that lie between two layers
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 load,           // new images for flash and HBM
    input  wire                 start,          // activations and choices of a layer are in the files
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
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,
    input  wire  [NS-1:0][XB_W-1:0] cfg_sa,
    // models
    input  wire  [15:0]         cfg_tr, cfg_lat,
    input  wire  [9:0]          cfg_rate, cfg_retry_pm, cfg_stall_pm, cfg_hrate, cfg_hlat, cfg_hstop,
    input  wire  [9:0]          cfg_wstop,      // chance in 1,024 cycles that HBM takes no writes for a time and goes on with reads
    input  wire  [7:0]          cfg_rest,       // chance in 256 that the reader of the sums, the store or the router rest
    input  wire  [31:0]         cfg_seed,
    input  wire  [31:0]         cfg_layers, cfg_tokens, cfg_lines, cfg_att,
    input  wire  [31:0]         cfg_due,        // ends of sums to come in this layer, over all channels
    input  wire  [1:0][LN_W:0]  cfg_part,       // speed runs with some of the channels of the product, each with its full share of groups:
                                                // inputs / 64 that are copied and that come back from the channels which are there; 0: all
    output logic                ready,          // all sums of the layer are out and in the file
    output logic [31:0]         cycles, n_done, n_sum, n_hbf, n_hw, n_hr, n_live, n_back,
    output logic [31:0]         n_dn, n_up, n_cm, n_as,     // words and commands at the start of the chain, lines from the activation store
    output logic [31:0]         n_wait,         // cycles a channel's word waits for a place on the chain, sum over the channels
    output logic [31:0]         t_weight, t_sum,            // last weights into a tile, last sum out
    output logic [31:0]         m_rows, m_ring, m_lots,     // most rows behind a tile, words in a ring, lots in work
    output logic [NCH-1:0][7:0] viol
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
        .cfg_ring(cfg_ring[HA_W:0]), .*);

    string dir;
    initial if (!$value$plusargs("work=%s", dir)) dir = ".";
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

    logic [NCH-1:0][31:0] hw, hr, ring;
    logic [NCH-1:0][1:0][31:0] rows;
    logic [NCH-1:0] held;
    for (genvar i = 0; i < NCH; i++) begin : ch
        logic [3:0][35:0] ara;                  // all channels lie one after the other in the image
        always_comb for (int p = 0; p < 4; p++) ara[p] = ar_addr[i][p] + (36'(i) << (MEM_LG - $clog2(NCH) + 6));
        hbf_ch_model #(.BANK_LG(BANK_LG+2), .MEM_LG(MEM_LG)) u_hbf (
            .clk, .rst_n, .cfg_tr, .cfg_tr_blk(16'd0), .cfg_tr_wl(16'd0), .cfg_lat, .cfg_rate, .cfg_shuffle(1'b1), .cfg_retry_pm, .cfg_cecc_pm(10'd0),
            .cfg_stall_pm, .cfg_bad_page(24'hFFFFFF), .cfg_use_mem(1'b1),
            .ar_valid(ar_valid[i]), .ar_ready(ar_ready[i]), .ar_id(ar_id[i]), .ar_addr(ara), .ar_len(ar_len[i]), .ar_user(ar_user[i]),
            .r_valid(r_valid[i]), .r_ready(r_ready[i]), .r_id(r_id[i]), .r_data(r_data[i]), .r_user(r_user[i]), .viol(viol[i]), .senses(), .opens(), .sense_ns());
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
        // observers
`ifdef NETLISTS                                 // the blocks are netlists: nobody can look into them
        assign rows[i] = '0;
        assign ring[i] = '0;
        assign held[i] = 1'b0;
`else
        assign rows[i] = {32'(2*ROWS) - 32'(dut.ch[i].u_ch.u_strip.u_b.u_res.free), 32'(2*ROWS) - 32'(dut.ch[i].u_ch.u_strip.u_a.u_res.free)};
        logic [HA_W:0] in_ring;
        assign in_ring = dut.ch[i].u_ch.u_strip.u_mid.u_stage.ring_wp - dut.ch[i].u_ch.u_strip.u_mid.u_stage.ring_rp;
        assign ring[i] = 32'(in_ring);
        assign held[i] = dut.ch[i].u_ch.u_strip.u_mid.u_station.h_v && dut.ch[i].u_ch.u_strip.u_mid.u_station.up_v_i[dut.ch[i].u_ch.u_strip.u_mid.u_station.h.lane];
`endif
        assign pd_valid[i] = v[LAT-1];
        assign pd_data[i]  = d[LAT-1];
    end

    // ------------------------------------------------- how busy everything is
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {n_dn, n_up, n_cm, n_as, n_wait, t_weight, t_sum, m_rows, m_ring, m_lots} <= '0;
        else begin
            automatic logic [31:0] a = m_rows, b = m_ring, c = 32'($countones(~dut.u_disp.u_dispatch.q_free));
            for (int i = 0; i < NCH; i++) begin
                for (int k = 0; k < 2; k++) if (rows[i][k] > a) a = rows[i][k];
                if (ring[i] > b) b = ring[i];
            end
            m_rows <= a;
            m_ring <= b;
            if (c > m_lots) m_lots <= c;
            n_dn   <= n_dn + 32'($countones(dut.dn_v[0]));
            n_up   <= n_up + 32'($countones(dut.up_v[0]));
            n_cm   <= n_cm + 32'(dut.cm_v[0]);
            n_as   <= n_as + 32'(dut.as_valid);
            n_wait <= n_wait + 32'($countones(held));
            if (ev_tile != '0)             t_weight <= cycles;
            if ((o_valid & o_ready) != '0) t_sum    <= cycles;
        end

    always @(posedge start) if (cfg_part != '0) begin      // the dispatcher has its own, the other is for the checks
        force dut.cfg_lines        = cfg_part;
        force dut.u_disp.cfg_lines = cfg_part;
    end

    // ------------------------------------------------- the attention part
    logic [287:0] xs [1 << 16];                 // token after token
    logic [31:0]  cs [1 << 13];                 // {gate, expert}
    int           ly, at, wait_for, fd;
    enum logic [1:0] {IDLE, PAUSE, ACT, PICK} st;
    logic         busy, started, start_q, go;   // busy: the layer's lists are not free again
    assign go = start && !start_q;
    initial fd = $fopen({dir, "/sums.txt"}, "w");
    always @(negedge rst_n) begin               // a run that was cut off leaves nothing behind
        $fclose(fd);
        fd = $fopen({dir, "/sums.txt"}, "w");
    end
    final $fclose(fd);
    always @(posedge start) begin
        $readmemh({dir, "/x.hex"}, xs);
        $readmemh({dir, "/c.hex"}, cs);
    end
    assign ly_valid = rst_n && ly < int'(cfg_layers);
    assign ly_page  = PG_W'(ly * (int'(cfg_nf) * (int'(cfg_pages[0]) + int'(cfg_pages[1])) + LY_GAP));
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
                           if (at == int'(cfg_tokens) * int'(cfg_lines) - 1) begin at <= 0; st <= PICK; c_valid <= 1'b1; end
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
                    $fdisplay(fd, "%0d %0d %0d %0d %064h", i, o_token[i], o_index[i], o_last[i], o_data[i]);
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
            // A layer without any sum ends with layer_done alone.
            if (go) ready <= 1'b0;
            else if (!ready && started && !busy && n_done + e == cfg_due) begin
                ready <= 1'b1;
                $fflush(fd);
            end
        end
    // ------------------------------------------------- +log: the life of every lot, for the search after a mistake
    bit log;
    initial log = $test$plusargs("log") != 0;
    always_ff @(posedge clk) if (log && cycles != '0) begin
        if (dut.u_disp.u_dispatch.op_valid)
            $display("%0d open lot %0d: expert %0d%s, %0d tokens%s, rows from %0d", cycles, dut.u_disp.u_dispatch.op_q, dut.u_disp.u_dispatch.op_e, dut.u_disp.u_dispatch.op_res ? " (resident)" : "",
                     dut.u_disp.u_dispatch.op_tok, dut.u_disp.u_dispatch.op_last ? ", last" : "", dut.u_disp.u_dispatch.op_row);
        if (dut.cm_v[0] && dut.cm_op[0] == TK) $display("%0d send tk %p", cycles, tk_t'(dut.cm_d[0][$bits(tk_t)-1:0]));
        if (dut.cm_v[0] && dut.cm_op[0] == RJ) $display("%0d send rj %p", cycles, rj_t'(dut.cm_d[0]));
        for (int q = 0; q < NQ; q++) if (dut.ev[0][EV_DOWN+q]) $display("%0d all channels have stored lot %0d", cycles, q);
        if (dut.u_disp.u_dispatch.rt_done) $display("%0d lot %0d is free", cycles, dut.u_disp.u_dispatch.rt_q);
        if (layer_done) $display("%0d layer is done", cycles);
    end
`ifndef NETLISTS
    for (genvar i = 0; i < NCH; i++) begin : lg
        always_ff @(posedge clk) if (log && cycles != '0) begin
            if (dut.ch[i].u_ch.u_strip.u_mid.tk_valid && dut.ch[i].u_ch.u_strip.u_mid.tk_ready)
                $display("%0d   channel %0d takes tokens: part %0d kind %0d lot %0d, %0d%s", cycles, i, dut.ch[i].u_ch.u_strip.u_mid.tk.part, dut.ch[i].u_ch.u_strip.u_mid.tk.kind, dut.ch[i].u_ch.u_strip.u_mid.tk.q, dut.ch[i].u_ch.u_strip.u_mid.tk.tok, dut.ch[i].u_ch.u_strip.u_mid.tk.last ? ", last" : "");
            for (int k = 0; k < 2; k++) if (dut.ch[i].u_ch.u_strip.u_mid.sg_valid[k] && dut.ch[i].u_ch.u_strip.u_mid.sg_ready[k])
                $display("%0d   channel %0d tile %0d starts lot %0d kind %0d group %0d, %0d rows%s", cycles, i, k, dut.ch[i].u_ch.u_strip.u_mid.sg_tag[k][Q_W-1:0], dut.ch[i].u_ch.u_strip.u_mid.sg_tag[k][Q_W],
                         dut.ch[i].u_ch.u_strip.u_mid.sg_grp[k], dut.ch[i].u_ch.u_strip.u_mid.sg_tok[k], dut.ch[i].u_ch.u_strip.u_mid.sg_tag[k][Q_W+1] ? " (job)" : "");
            for (int q = 0; q < NQ; q++) if (dut.ch[i].u_ch.u_strip.u_mid.ev_down[q]) $display("%0d   channel %0d has stored lot %0d", cycles, i, q);
        end
    end
`endif

    always_comb begin
        n_hw = '0; n_hr = '0;
        for (int i = 0; i < NCH; i++) begin n_hw += hw[i]; n_hr += hr[i]; end
    end
endmodule
`default_nettype wire
