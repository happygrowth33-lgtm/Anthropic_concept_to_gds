// tb_eng: the adapter of an expert engine between a model of the network (net_model.sv) and an engine: the stand-in of eng_beh.svh, or with ENGINE_REAL the circuit with models of flash, HBM and
// the store of the down results. All comes from files in +work=<dir> and goes to files there; test_eng.py writes the first and judges the second.
`default_nettype none
module tb_eng import eng_pkg::*; #(
`ifdef CONNECTED
    parameter int CORE = 0,
`endif
    parameter int NCH = 2, parameter int ROWS = 4,
    parameter int LOW = 2, HALF = 0, VT = 1, DIE = 0, PORT_LG = 1, COL_LG = 1, YA0 = 0, YA1 = 0, YB0 = 0, YB1 = 0, CTL_X = 0, CTL_Y = 3, VEC_Y = 3,
    // the engine and its memories, see tb/engine/tb_engine.sv
    parameter int BANK_LG = 5, parameter int SLOT_LG = 6, parameter int XA_W = 9, parameter int PART_LG = 5, parameter int HA_W = 13, parameter int HAD_W = 15, parameter int FIFO_LG = 7, parameter int BUF_LG = 3,
    parameter int MEM_LG = 20, parameter int STORE_LG = PS_W
`ifdef CONNECTED
) (
    input wire clk, rst_n,
    input wire [NCH-1:0] online,
`ifdef DISTRIBUTED
    output wire [NCH-1:0] mem_w, mem_r,
    input  wire [NCH-1:0] mem_wr, mem_rr, mem_dv,
    output wire [NCH-1:0][HAD_W-1:0] mem_wa, mem_ra,
    output wire [NCH-1:0][2047:0] mem_wd,
    input  wire [NCH-1:0][2047:0] mem_rd,
`endif
    output connected_pkg::req_t [NCH-1:0][3:0] req,
    input wire [NCH-1:0][3:0] take,
    input connected_pkg::rsp_t [NCH-1:0][3:0] rsp,
    output wire [NCH-1:0][3:0] accept
);
`else
);
    /* verilator lint_off SYNCASYNCNET */
    logic clk = 1'b0, rst_n = 1'b1;
    /* verilator lint_on SYNCASYNCNET */
    always #0.5 clk = !clk;
    initial begin
        #0.1 rst_n = 1'b0;
`ifdef ENGINE_REAL
        // pe_group_fp4 has another reset synchronizer behind npu_spine.
        // If the spine starts at zero the group sees its first reset at
        // the first clock. No input can be accepted during this interval.
        $assertoff;
        @(negedge clk);
        if (rst_n) $fatal(1, "engine reset was not held");
        $asserton;
`endif
        repeat (20) @(negedge clk);
        rst_n = 1'b1;
    end
`endif
    longint now = 0;
    always @(posedge clk) now <= now + 1;
    string dir;
    function automatic int arg(input string n, input int d);
        automatic int v;
        arg = $value$plusargs({n, "=%d"}, v) ? v : d;
    endfunction
    logic [3:0] my_x;
    logic [4:0] my_y;
    logic       my_die, my_half;
    logic [NCH-1:0] links_up;
    int         limit, up_at, up_ch, max;       // the links are up from cycle up_at on; only that of channel up_ch, if it is given, the others from the start
    initial begin
        if (!$value$plusargs("work=%s", dir)) dir = ".";
`ifdef CONNECTED
        dir = $sformatf("%s/core%0d", dir, CORE);
`endif
        void'($urandom(arg("seed", 1)));
        my_x = 4'(arg("ex", 0)); my_y = 5'(arg("ey", 1)); my_die = arg("die", 0) != 0; my_half = arg("half", 0) != 0;
        limit = arg("limit", 60000); up_at = arg("up_at", 0); up_ch = arg("up_ch", -1); max = arg("max", 100_000_000);
    end
`ifdef CONNECTED
    assign links_up = online;
`else
    always_comb for (int i = 0; i < NCH; i++) links_up[i] = now >= longint'(up_at) || up_ch >= 0 && i != up_ch;
`endif

    // ------------------------------------------------------------ network
    logic          si_valid, si_ready, so_valid, so_ready, done;
    logic [633:0]  si_d, so_d;
    longint        n_hwq, n_in, n_wait;
`ifdef DISTRIBUTED
    wire to_net, from_net, can_send, can_recv;
    wire [633:0] delivered, outgoing;
    if (CORE == 1) begin : remote_engine
`ifdef PACKAGE_CLOCKED
        wire [1:0] m_tx_valid, m_tx_ready, m_rx_valid, m_rx_ready;
        wire [1:0][2115:0] m_tx_data, m_rx_data;
        job_hub hub (.clk, .rst_n, .m_tx_valid, .m_tx_ready, .m_tx_data, .m_rx_valid, .m_rx_ready, .m_rx_data);
        peer link (.clk, .rst_n, .m_tx_valid, .m_tx_ready, .m_tx_data, .m_rx_valid, .m_rx_ready, .m_rx_data,
`else
        peer link (.clk, .rst_n, .m_tx_valid('0), .m_rx_ready('1), .m_tx_data('0),
`endif
                   .tx_valid({si_valid,from_net}), .tx_ready({si_ready,can_send}),
                   .tx_data({si_d,outgoing}), .rx_valid({so_valid,to_net}), .rx_ready({so_ready,can_recv}),
                   .rx_data({so_d,delivered}));
    end else begin : local_engine
        assign {so_valid, so_d, can_send} = {from_net, outgoing, so_ready};
        assign {to_net, delivered, si_ready} = {si_valid, si_d, can_recv};
    end
    net_model #(.CORE(CORE)) u_net (.clk, .rst_n, .now, .my_die,
        .si_valid(to_net), .si_ready(can_recv), .si_d(delivered),
        .so_valid(from_net), .so_ready(can_send), .so_d(outgoing), .done, .n_hwq, .n_in, .n_wait);
`else
    net_model
`ifdef CONNECTED
        #(.CORE(CORE))
`endif
        u_net (.clk, .rst_n, .now, .my_die, .si_valid, .si_ready, .si_d, .so_valid, .so_ready, .so_d, .done, .n_hwq, .n_in, .n_wait);
`endif

    // ------------------------------------------------------------ adapter and engine
    logic [E_W:0]        cfg_nf, cfg_nr;
    logic [G_W-1:0]      cfg_first, c_expert;
    logic [K_W-1:0]      cfg_ktop, c_slot;
    logic                cfg_s32, ly_valid, ly_ready, x_valid, x_ready, xw_valid, c_valid, c_ready, c_last, layer_done;
    logic [1:0][5:0]     cfg_grps, cfg_pad;
    logic [1:0][6:0]     cfg_units;
    logic [1:0][15:0]    cfg_pages;
    logic signed [5:0]   cfg_exp_i, cfg_exp_o, cfg_exp_d;
    logic [HA_W:0]       cfg_ring;
    logic [16:0]         x_word;
    logic [575:0]        x_data;
    logic [HM_W-1:0]     cfg_rwords, cfg_rdown, ly_res;
    logic [1:0][NQ-1:0]  cfg_qmask;
    logic [1:0][NS-1:0]  cfg_smask;
    logic [1:0]          cfg_lead, cfg_ahead;
    logic                eng_idle;
    logic [NQ-1:0][XB_W-1:0] cfg_qa;
    logic [NS-1:0][XB_W-1:0] cfg_sa;
    logic [PG_W-1:0]     ly_page;
    logic [TOK_W-1:0]    xw_token, c_token;
    logic [LN_W-1:0]     xw_line;
    logic [3:0][71:0]    xw_data;
    logic [15:0]         c_gate;
    logic [NCH-1:0]      o_valid, o_ready, o_last;
    logic [NCH-1:0][TOK_W-1:0] o_token;
    logic [NCH-1:0][GD_W+1:0]  o_index;
    logic [NCH-1:0][7:0][31:0] o_data;
    logic [NCH-1:0][3:0] ar_valid, ar_ready, r_valid, r_ready, ev_fatal, ev_refresh;
    logic [NCH-1:0][3:0][13:0] ar_id, r_id;
    logic [NCH-1:0][3:0][35:0] ar_addr;
    logic [NCH-1:0][3:0][7:0] ar_len;
    logic [NCH-1:0][3:0][8:0] ar_user, r_user;
    logic [NCH-1:0][3:0][511:0] r_data;
    logic [NCH-1:0] hw_valid, hw_ready, hr_valid, hr_ready, hd_valid, pw_valid, pw_ready, pr_valid, pr_ready, pd_valid;
    logic [NCH-1:0][HAD_W-1:0] hw_addr, hr_addr;
    logic [NCH-1:0][2047:0] hw_data, hd_data;
    logic [NCH-1:0][PS_W-1:0] pw_addr, pr_addr;
    logic [NCH-1:0][511:0] pw_data, pd_data;
    logic [NCH-1:0][1:0] ev_tile;
    logic [NCH-1:0][3:0] ev_valid;
    logic [NCH-1:0][3:0][26:0] ev_d;            // {lost, code, page}
    logic [NCH-1:0]      cp_valid, cp_ready, dn_valid, er_valid;
    logic [75:0]         cp_d;
    logic [NCH-1:0][7:0] dn_tag;
    logic [NCH-1:0][3:0] dn_err, er_code;
    logic [NCH-1:0][21:0] er_page;
    logic [NCH-1:0][1:0] er_lane;
    logic [24:0]         store_base;
    eng_adapter #(.NCH(NCH), .HA_W(HA_W), .LOW(LOW), .HALF(HALF), .VT(VT), .DIE(DIE), .PORT_LG(PORT_LG), .COL_LG(COL_LG), .ROW_Y({5'(YB1), 5'(YB0), 5'(YA1), 5'(YA0)}), .CTL_X(CTL_X), .CTL_Y(CTL_Y), .VEC_Y(VEC_Y)) u_ad (.*);
    assign eng_idle = 1'b1;                     // see eng_adapter: only asked before constants change
    copy_beh #(.NCH(NCH)) u_copy (.*);

    // what the adapter gives out, for the judge
    int fe;
    initial #0.01 fe = $fopen({dir, "/eng.txt"}, "w");
    final $fclose(fe);
    always @(posedge clk) if (rst_n) begin
        if (ly_valid && ly_ready) $fdisplay(fe, "L %0d %0d %0d %h", now, ly_page, ly_res, {cfg_nf, cfg_nr, cfg_first, cfg_ktop, cfg_s32, cfg_grps, cfg_units, cfg_pad, cfg_pages, cfg_exp_i, cfg_exp_o, cfg_exp_d, 21'(cfg_ring), cfg_rwords, cfg_rdown, cfg_qmask, cfg_smask, cfg_lead, cfg_qa, cfg_sa});
        if (x_valid && x_ready) $fdisplay(fe, "X %0d %0d %h", now, x_word, x_data);
        if (c_valid && c_ready) $fdisplay(fe, "C %0d %0d %0d %0d %0d %0d", now, c_token, c_slot, c_expert, c_gate, c_last);
        if (layer_done) $fdisplay(fe, "D %0d", now);
        for (int i = 0; i < NCH; i++) if (cp_valid[i] && cp_ready[i]) $fdisplay(fe, "P %0d %0d %h", now, i, cp_d);
    end
    a_x_hold: assert property (@(posedge clk) disable iff (!rst_n) x_valid && !x_ready |=> x_valid && $stable({x_word, x_data}));

    // lost pages and wishes for a refresh, by file: <cycle> <channel> <lane> <lost, code, page as one number>
    typedef struct {longint t; int ch, lane; logic [26:0] d;} ev_t;
    ev_t evq [$];
    initial begin
        automatic int f, c, l, d, t;
        #0.01 f = $fopen({dir, "/events.txt"}, "r");
        if (f != 0) begin while ($fscanf(f, "%d %d %d %d", t, c, l, d) == 4) evq.push_back('{longint'(t), c, l, 27'(d)}); $fclose(f); end
    end
`ifndef ENGINE_REAL
    always @(posedge clk) begin
        ev_valid <= '0;
        while (evq.size() != 0 && evq[0].t <= now) begin
            ev_valid[evq[0].ch][evq[0].lane] <= 1'b1; ev_d[evq[0].ch][evq[0].lane] <= evq[0].d;
            void'(evq.pop_front());
        end
    end
    int x_gap;
    initial x_gap = arg("xgap", 0);
    always @(posedge clk) x_ready <= $urandom_range(999) >= x_gap;
    assign {xw_valid, xw_token, xw_line, xw_data} = '0;
`else
    eng_act_half u_half (.*);
`endif
    expert_engine #(.NCH(NCH), .ROWS(ROWS), .BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .HAD_W(HAD_W), .BUF_LG(BUF_LG)) u_eng (.*);

`ifdef ENGINE_REAL
    localparam int LAT = 6;
    logic load = 1'b0;
    initial begin #2 load = 1'b1; end
    logic [NCH-1:0][7:0] viol;
    int   f_tr, f_retry, f_stall, h_rate, h_lat, h_stop, s_rest;
    initial begin f_tr = arg("tr", 1000); f_retry = arg("retry", 0); f_stall = arg("stall", 0); h_rate = arg("hrate", 205); h_lat = arg("hlat", 100); h_stop = arg("hstop", 0); s_rest = arg("rest", 0); end
    longint n_hbf = 0;
    always @(posedge clk) if (rst_n) begin
        automatic int k = 0;
        for (int i = 0; i < NCH; i++) k += $countones(r_valid[i] & r_ready[i]);
        n_hbf <= n_hbf + longint'(k);
    end
    for (genvar i = 0; i < NCH; i++) begin : ch
        // expert_engine only exports the summary flags. The adapter needs
        // the page and status from each read port, including idle cycles.
        assign ev_valid[i] = u_eng.ch[i].u_ch.ev_v;
        assign ev_d[i] = u_eng.ch[i].u_ch.ev;
`ifdef CONNECTED
        assign viol[i] = '0;
        for (genvar p = 0; p < 4; p++) begin
            assign req[i][p] = {ar_valid[i][p], ar_id[i][p], ar_addr[i][p], ar_len[i][p], ar_user[i][p]};
            assign {r_valid[i][p], r_id[i][p], r_data[i][p], r_user[i][p]} =
                {rsp[i][p].valid, rsp[i][p].id, rsp[i][p].data, rsp[i][p].user};
        end
        assign ar_ready[i] = take[i];
        assign accept[i] = r_ready[i];
`else
        logic [3:0][35:0] ara;                  // all channels lie one after the other in the image
        always_comb for (int p = 0; p < 4; p++) ara[p] = ar_addr[i][p] + (36'(i) << (MEM_LG - $clog2(NCH) + 6));
        hbf_ch_model #(.BANK_LG(BANK_LG+2), .MEM_LG(MEM_LG)) u_hbf (
            .clk, .rst_n, .cfg_tr(16'(f_tr)), .cfg_tr_blk(16'd0), .cfg_tr_wl(16'd0), .cfg_lat(16'd100), .cfg_rate(10'd192), .cfg_shuffle(1'b1), .cfg_retry_pm(10'(f_retry)), .cfg_cecc_pm(10'd0),
            .cfg_stall_pm(10'(f_stall)), .cfg_bad_page(24'(arg("bad_page", 32'h00FFFFFF))), .cfg_use_mem(1'b1),
            .ar_valid(ar_valid[i]), .ar_ready(ar_ready[i]), .ar_id(ar_id[i]), .ar_addr(ara), .ar_len(ar_len[i]), .ar_user(ar_user[i]),
            .r_valid(r_valid[i]), .r_ready(r_ready[i]), .r_id(r_id[i]), .r_data(r_data[i]), .r_user(r_user[i]), .viol(viol[i]), .senses(), .opens(), .sense_ns());
`endif
`ifdef DISTRIBUTED
        assign {mem_w[i], mem_wa[i], mem_wd[i]} = {hw_valid[i], hw_addr[i], hw_data[i]};
        assign {mem_r[i], mem_ra[i]} = {hr_valid[i], hr_addr[i]};
        assign {hw_ready[i], hr_ready[i], hd_valid[i], hd_data[i]} = {mem_wr[i], mem_rr[i], mem_dv[i], mem_rd[i]};
`else
        hbm_model #(.A_W(HAD_W)) u_hbm (
            .clk, .rst_n, .cfg_rate(10'(h_rate)), .cfg_lat(10'(h_lat)), .cfg_stop_pm(10'(h_stop)), .w_valid(hw_valid[i]), .w_ready(hw_ready[i]), .w_addr(hw_addr[i]), .w_data(hw_data[i]),
            .r_valid(hr_valid[i]), .r_ready(hr_ready[i]), .r_addr(hr_addr[i]), .d_valid(hd_valid[i]), .d_data(hd_data[i]), .n_w(), .n_r());
        always @(posedge load) begin
`ifndef CONNECTED
            $readmemh({dir, "/flash.hex"}, u_hbf.mem);
`endif
            $readmemh($sformatf("%s/hbm%0d.hex", dir, i), u_hbm.mem);
        end
`endif
        logic [511:0]          mem [1 << STORE_LG];
        logic [LAT-1:0]        v;
        logic [LAT-1:0][511:0] d;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                v <= '0;
                {pw_ready[i], pr_ready[i]} <= '0;
            end else begin
                v           <= {v[LAT-2:0], pr_valid[i] && pr_ready[i]};
                pw_ready[i] <= $urandom_range(255) >= s_rest;
                pr_ready[i] <= $urandom_range(255) >= s_rest;
            end
        always_ff @(posedge clk) begin
            if (pw_valid[i] && pw_ready[i]) mem[pw_addr[i][STORE_LG-1:0]] <= pw_data[i];
            d <= {d[LAT-2:0], pw_valid[i] && pw_ready[i] && pw_addr[i] == pr_addr[i] ? pw_data[i] : mem[pr_addr[i][STORE_LG-1:0]]};
        end
        assign pd_valid[i] = v[LAT-1];
        assign pd_data[i]  = d[LAT-1];
    end
`else
    assign {ar_ready, r_valid, r_id, r_data, r_user, hw_ready, hr_ready, hd_valid, hd_data, pw_ready, pr_ready, pd_valid, pd_data} = '0;
`endif

    // ------------------------------------------------------------ end
`ifndef CONNECTED
    longint seen = 0, moved = 0;
    always @(negedge clk) if (rst_n) begin
        automatic longint s = n_hwq + n_in
`ifdef ENGINE_REAL
            + n_hbf
`endif
            ;
        if (s != seen) begin seen = s; moved = now; end
        if (done) begin
            $display("END cycles %0d pieces %0d packets_in %0d waited %0d", now, n_hwq, n_in, n_wait);
            $finish;
        end else if (now - moved > longint'(limit) || now > longint'(max)) begin
            $display("STUCK at %0d", now);
            u_net.show();
            $finish;
        end
    end
`endif
endmodule
`default_nettype wire
