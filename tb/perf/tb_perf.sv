// tb_perf: one channel of a flash stack in the size of the product, with the circuits of both dies, from the tiles to the flash cells and to HBM.
//
//   compute die   npu_disp (the dispatcher of the stack), npu_flash_end and npu_strip (together npu_channel: two FP4 tiles of 32 rows, staging, sums)
//   HBM           perf_hbm: controller, PHY and eight HBM4 pseudo-channels, with the attention's reads in the pause between two layers
//   PHYs          phy_model, or phy_two with a clock for each die (CLOCKS = 2)
//   base die      hbf_base_die_ch: adapter, link end, the complete flash channel with its start, tables, error correction
//   core dies     nand_full, 128 planes, full from the start
//
// Not circuits but stand-ins: the attention part (a pause, then choices from a file), the activation store and the numbers in it (a function), the
// store of the down results (a RAM), the 15 other channels of the stack (their words on the chain towards the dispatcher: numbers from a function, at
// the times at which this channel makes its own), and what hbf_rst and hbf_aon do in the middle of the base die: one start, no other resets.
`timescale 1ps/1ps
`default_nettype none
module tb_perf import eng_pkg::*, perf_pkg::*; #(
    parameter int CLOCKS    = 1,
    // base die
    parameter int PL_LG     = 7,
    parameter int BLK_LG    = 10,
    parameter int LB_W      = 2,                // log2 of the blocks of a plane: 4 of 64 here, 2 GiB on the channel
    parameter int SPARES    = 1,
    parameter int STAGES    = 4,
    parameter int MEM_LG    = 12,               // 64-byte words of the table behind the contents of the flash
    // compute die
    parameter int NCH       = 16,
    parameter int ROWS      = 32,
    parameter int XA_W      = 12,
    parameter int PART_LG   = 7,
    parameter int HA_W      = 20,
    parameter int HAD_W     = 24,
    parameter int FIFO_LG   = 9,
    parameter int BUF_LG    = 5,
    // times of the sideband, shortened as in all benches
    parameter int SB_REPEAT = 4_000,
    parameter int SB_HOLD   = 16_000,
    parameter int SB_LIMIT  = 32_000
) (
    input  wire  [15:0]             half, phase, jitter,        // ps; of the clocks, phase and jitter with CLOCKS = 2 only
    input  wire                     power, rst_n,               // supplies of base die and core dies; reset of the compute die
    output logic                    clk,
    // the control processor's chain of registers
    input  wire                     cs_go,                      // changes: one access
    input  wire  [52:0]             cs,
    output logic [31:0]             ca, n_ca,
    output logic                    irq,
    // PHYs
    input  wire  [7:0]              w_lat,
    input  wire  [15:0]             w_sb_lat,
    input  wire  [31:0]             w_err,
    output logic                    active,
    output logic [15:0]             phy_state,
    output logic [31:0]             slips,
    output logic [1:0][31:0]        n_flits,
    // core dies
    input  wire  [15:0]             f_tr,
    input  wire  [31:0]             f_tprog, f_ters, f_rber,
    input  wire  [9:0]              f_shift_pm, f_stall_pm,
    output logic [31:0]             senses, n_fixed, n_uecc,
    output logic                    run, fatal, stopped, tables_ok, cattrip, shutdown,
    // engine, see rtl/engine/expert_engine.sv
    input  wire  [E_W:0]            cfg_nf, cfg_nr,
    input  wire  [G_W-1:0]          cfg_first,
    input  wire  [K_W-1:0]          cfg_ktop,
    input  wire                     cfg_s32,
    input  wire  [1:0][5:0]         cfg_grps,
    input  wire  [1:0][6:0]         cfg_units,
    input  wire  [1:0][5:0]         cfg_pad,
    input  wire  [1:0][15:0]        cfg_pages,
    input  wire  [5:0]              cfg_exp_i, cfg_exp_o, cfg_exp_d,
    input  wire  [31:0]             cfg_ring,
    input  wire  [HM_W-1:0]         cfg_rwords, cfg_rdown,
    input  wire  [1:0][NQ-1:0]      cfg_qmask,
    input  wire  [1:0][NS-1:0]      cfg_smask,
    input  wire  [1:0]              cfg_lead,
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,
    input  wire  [NS-1:0][XB_W-1:0] cfg_sa,
    // load
    input  wire                     load, start,                // load: the files of the run are there
    input  wire  [31:0]             cfg_layers, cfg_tokens,
    input  wire  [31:0]             cfg_wrap,                   // layers that the flash holds; behind them the first one comes again
    output logic                    finished,
    // what happened; everything else is in the files bins.csv, layers.csv and sums.txt in the folder +work=
    output logic [31:0]             cycles, at_layer, n_done, n_take, n_words, n_wrong, wrong, n_lost, n_refresh, n_live, n_back, n_hw, n_hr, n_k, n_sum,
    output logic [31:0]             m_ring, m_rows, t_first
);
    logic awake;                                                // resets are edges in a simulator: the checks count when the first ones have arrived
    initial begin $assertoff; awake = 1'b0; #1ns awake = 1'b1; #49ns if (!$test$plusargs("noassert")) $asserton; end      // long runs: the comparisons of data stay
    string dir;
    initial if (!$value$plusargs("work=%s", dir)) dir = ".";

    // ------------------------------------------------------------ clocks: clk of the compute die, lclk of the channel in the base die, refclk
    logic lclk, refclk;
    logic [15:0] h;
    assign h = half == '0 ? 16'd500 : half;
    initial begin clk = 1'b0; #1; forever begin #(h) clk = 1'b1; #(h) clk = 1'b0; end end
    initial begin refclk = 1'b0; #7; forever #2500 refclk = !refclk; end
    if (CLOCKS == 1) begin : one
        assign lclk = clk;
    end else begin : two
        int now_j, next_j;
        initial begin
            lclk = 1'b0; now_j = 0;
            #1 #(phase);
            forever begin
                next_j = jitter == '0 ? 0 : int'($urandom_range(32'(jitter)));
                #(int'(h) + next_j - now_j);
                now_j = next_j;
                lclk = 1'b1;
                #(h) lclk = 1'b0;
            end
        end
    end

    // ------------------------------------------------------------ RDI: [0] compute die, [1] base die
    logic [1:0]         lp_valid, lp_irdy, lp_stallack, lp_clk_ack, lp_wake_req, lp_linkerror, lp_cfg_vld, lp_cfg_crd, pl_trdy, pl_valid, pl_error,
                        pl_stallreq, pl_inband_pres, pl_clk_req, pl_wake_ack, pl_trainerror, pl_cfg_crd, pl_cfg_vld, sb_rst, mb_rst;
    logic [1:0][2047:0] lp_data, pl_data;
    logic [1:0][3:0]    lp_state_req, pl_state_sts;
    logic [1:0][31:0]   lp_cfg, pl_cfg;
    logic [1:0][31:0]   n_sb;
    if (CLOCKS == 1) begin : phy1
        phy_model u_phy (.clk, .sb_rst_n(sb_rst), .mb_rst_n(mb_rst), .cfg_lat(w_lat), .cfg_trdy_pm('0), .cfg_err(w_err), .bad_go('0), .cfg_sb_lat(w_sb_lat), .cfg_sb_lose('0),
            .cfg_sb_err('0), .cfg_drop_irq(1'b0), .do_retrain(1'b0), .do_linkerror(1'b0), .inj_go(1'b0), .inj_d('0), .inj_n('0), .log_n(), .log_i('0), .log_q(), .n_crd(),
            .state(phy_state), .*);
        assign slips = '0;
    end else begin : phy2
        phy_two u_phy (.clk({lclk, clk}), .sb_rst_n(sb_rst), .mb_rst_n(mb_rst), .cfg_lat(w_lat), .cfg_trdy_pm('0), .cfg_err(w_err), .bad_go('0), .cfg_sb_lat(w_sb_lat), .cfg_sb_lose('0),
            .cfg_sb_err('0), .do_retrain(1'b0), .do_linkerror(1'b0), .state(phy_state), .*);
    end

    // ------------------------------------------------------------ base die: what hbf_rst and hbf_aon would do at the first start
    logic        aon_rst_n, por_rst_n, on, lived, rq_valid, aq_valid, aq_we, aq_ack, is_awake;
    logic [2:0]  part_rst_n;
    logic [11:0] aq_addr;
    logic [31:0] aq_wdata, aq_rdata, ao_mem [1024];
    logic [7:0]  up;                                            // refclk cycles since the supplies are there
    logic [3:0]  ao_t;
    initial for (int i = 0; i < 1024; i++) ao_mem[i] = '0;
    always_ff @(posedge refclk or negedge power)
        if (!power) begin
            up <= '0; {aon_rst_n, por_rst_n, on, lived, aq_ack} <= '0; mb_rst[1] <= 1'b0; ao_t <= '0;
        end else begin
            if (up != '1) up <= up + 1'b1;
            aon_rst_n <= up > 8'd20;                            // and the sideband
            por_rst_n <= up > 8'd80;                            // adapter, link, channel
            on        <= up > 8'd96;
            mb_rst[1] <= up > 8'd112;                           // the PHY last
            lived     <= lived | is_awake;
            ao_t      <= aq_valid && !aq_ack ? ao_t + 4'd1 : '0;
            aq_ack    <= aq_valid && !aq_ack && ao_t == 4'd9;
            if (ao_t == 4'd9 && aq_we) ao_mem[aq_addr[11:2]] <= aq_wdata;
            aq_rdata  <= ao_mem[aq_addr[11:2]];
            assert (!rq_valid) else $error("the channel asks for a reset");
        end
    assign sb_rst[1] = aon_rst_n;

    logic [1:0]                 nc_valid, nc_ready, nr_ready, nd_valid, nd_free, nq_valid, ni_valid;
    logic [1:0][2:0]            nc_op, nc_lvl;
    logic [1:0][PL_LG-1:0]      nc_plane, nd_plane, ni_plane;
    logic [1:0][hbf_mgt_pkg::PB_W+BLK_LG-1:0] nc_row;
    logic [1:0][4:0]            nd_beat, ni_beat;
    logic [1:0][1151:0]         nq_data, ni_data;
    logic [(1<<PL_LG)-1:0]      np_data, np_idle, np_fail;
    hbf_base_die_ch #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(STAGES), .IRQ_REPEAT(8_192), .CSR_LIMIT(4_096),
                      .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u_dev (
        .refclk, .lclk, .aon_rst_n, .sb_rst_n(aon_rst_n), .adp_on(on), .link_on(on), .ch_on(on), .adp_rst_n(por_rst_n), .link_rst_n(por_rst_n), .ch_rst_n(por_rst_n),
        .rq_valid, .rq_type(), .quiet(), .part_rst_n, .aq_valid, .aq_we, .aq_addr, .aq_wdata, .aq_ack, .aq_rdata, .cold(1'b1), .lived, .run, .fatal, .stopped, .tables_ok,
        .awake(is_awake), .cattrip, .light(), .shutdown, .tj(8'd100),                   // 50 C
        .r_lp_valid(lp_valid[1]), .r_lp_irdy(lp_irdy[1]), .r_lp_data(lp_data[1]), .r_pl_trdy(pl_trdy[1]), .r_pl_valid(pl_valid[1]), .r_pl_data(pl_data[1]), .r_pl_error(pl_error[1]),
        .r_lp_state_req(lp_state_req[1]), .r_pl_state_sts(pl_state_sts[1]), .r_pl_stallreq(pl_stallreq[1]), .r_lp_stallack(lp_stallack[1]), .r_pl_inband_pres(pl_inband_pres[1]),
        .r_pl_clk_req(pl_clk_req[1]), .r_lp_clk_ack(lp_clk_ack[1]), .r_lp_wake_req(lp_wake_req[1]), .r_pl_wake_ack(pl_wake_ack[1]), .r_lp_linkerror(lp_linkerror[1]),
        .r_pl_trainerror(pl_trainerror[1]), .r_lp_cfg(lp_cfg[1]), .r_lp_cfg_vld(lp_cfg_vld[1]), .r_pl_cfg_crd(pl_cfg_crd[1]), .r_pl_cfg(pl_cfg[1]), .r_pl_cfg_vld(pl_cfg_vld[1]),
        .r_lp_cfg_crd(lp_cfg_crd[1]),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .nr_ready, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data, .pins_clk(), .pins_rst_n());
    nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(8), .NBLK((1 << LB_W) + SPARES + 1), .MEM_LG(MEM_LG), .SCR(1)) u_nand (
        .clk(lclk), .rst_n(power), .cfg_tr(f_tr), .cfg_tr_blk('0), .cfg_tr_wl('0), .cfg_tprog(f_tprog), .cfg_ters(f_ters), .cfg_rber(f_rber),
        .cfg_shift_pm(f_shift_pm), .cfg_shift_max(3'd3), .cfg_bad_page('1), .cfg_pfail_pm('0), .cfg_stall_pm(f_stall_pm), .cfg_use_mem(1'b1), .cfg_new(1'b0),
        .cfg_fbad_pm('0), .cfg_trst_up(32'd200), .cfg_trst(32'd200), .bk_valid(1'b0), .bk_op('0), .bk_page('0), .bk_beat('0), .bk_data('0), .bk_q(), .bk_next(),
        .nr_ready, .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle, .np_fail, .nd_valid, .nd_plane, .nd_beat, .nd_free,
        .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data, .senses, .opens(), .sense_ns());

    // ------------------------------------------------------------ compute die: dispatcher, flash end, strip
    localparam int CF_W = HA_W + 1 + 1 + 12 + 14 + 12 + 32 + 18 + NQ*XB_W;
    logic                       clk_f, rst_f_n, ca_v, ly_valid, ly_ready, c_valid, c_ready, c_last, layer_done, as_valid, ad_valid;
    logic                       hw_valid, hw_ready, hr_valid, hr_ready, hd_valid, pw_valid, pw_ready, pr_valid, pr_ready, pd_valid, o_valid, o_last;
    logic [31:0]                ca_d;
    logic [3:0]                 l_v, dn_v, up_v, up_v_i;
    logic [3:0][511:0]          l_d;
    logic [135:0]               um;
    logic [327:0]               dm;
    logic [PG_W-1:0]            ly_page;
    logic [HM_W-1:0]            ly_res;
    logic [TOK_W-1:0]           c_token, o_token;
    logic [K_W-1:0]             c_slot;
    logic [G_W-1:0]             c_expert;
    logic [15:0]                c_gate;
    logic [TOK_W+LN_W-1:0]      as_addr;
    logic [3:0][71:0]           ad_data, dn_data, up_data, up_data_i;
    logic [3:0][ROW_W-1:0]      dn_row, up_row, up_row_i;
    logic [3:0][XB_W-1:0]       dn_addr, up_addr, up_addr_i;
    logic [3:0][Q_W-1:0]        up_q, up_q_i;
    logic                       cm_v;
    op_t                        cm_op;
    logic [CM_W-1:0]            cm_d;
    logic [EV_W-1:0]            ev;
    logic [HAD_W-1:0]           hw_addr, hr_addr;
    logic [2047:0]              hw_data, hd_data;
    logic [PS_W-1:0]            pw_addr, pr_addr;
    logic [511:0]               pw_data, pd_data;
    logic [GD_W+1:0]            o_index;
    logic [7:0][31:0]           o_data;
    logic [1:0]                 ev_tile;
    npu_disp #(.ROWS(ROWS)) u_disp (.*);
    npu_strip #(.NCH(NCH), .ROWS(ROWS), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .HAD_W(HAD_W), .FIFO_LG(FIFO_LG), .BUF_LG(BUF_LG)) u_strip (
        .clk, .rst_n, .ch_i('0), .ch_o(), .last_i(1'b1), .last_o(), .clk_f, .rst_f_n,
        .cfg_i(CF_W'({cfg_ring[HA_W:0], cfg_s32, cfg_grps, cfg_units, cfg_pad, cfg_pages, cfg_exp_i, cfg_exp_o, cfg_exp_d, cfg_qa})), .cfg_o(),
        .dn_v_i(dn_v), .dn_row_i(dn_row), .dn_addr_i(dn_addr), .dn_data_i(dn_data), .cm_v_i(cm_v), .cm_op_i(cm_op), .cm_d_i(cm_d),
        .up_v_o(up_v), .up_q_o(up_q), .up_row_o(up_row), .up_addr_o(up_addr), .up_data_o(up_data), .ev_o(ev),
        .dn_v_o(), .dn_row_o(), .dn_addr_o(), .dn_data_o(), .cm_v_o(), .cm_op_o(), .cm_d_o(), .up_v_i, .up_q_i, .up_row_i, .up_addr_i, .up_data_i, .ev_i('0),
        .ul_v_i(l_v), .ul_d_i(l_d), .um_i(um), .dl_v_o(), .dl_d_o(), .dm_o(dm),
        .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready, .hr_addr, .hd_valid, .hd_data,
        .pw_valid, .pw_ready, .pw_addr, .pw_data, .pr_valid, .pr_ready, .pr_addr, .pd_valid, .pd_data,
        .o_valid, .o_ready(1'b1), .o_token, .o_index, .o_last, .o_data, .ev_tile,
        .fw_valid(), .fw_ready(1'b1), .cu_k('0), .cu_d('0), .cu_ready(), .cs());                // no copies here, see tb/soc/dma
    logic go_q;
    initial go_q = 1'b0;
    always @(posedge clk) go_q <= cs_go;
    npu_flash_end #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT), .REG_LIMIT(12_000)) u_flash (.clk(clk_f), .rst_n(rst_f_n),
        .r_lp_valid(lp_valid[0]), .r_lp_irdy(lp_irdy[0]), .r_lp_data(lp_data[0]), .r_pl_trdy(pl_trdy[0]), .r_pl_valid(pl_valid[0]), .r_pl_data(pl_data[0]), .r_pl_error(pl_error[0]),
        .r_lp_state_req(lp_state_req[0]), .r_pl_state_sts(pl_state_sts[0]), .r_pl_stallreq(pl_stallreq[0]), .r_lp_stallack(lp_stallack[0]), .r_pl_inband_pres(pl_inband_pres[0]),
        .r_pl_clk_req(pl_clk_req[0]), .r_lp_clk_ack(lp_clk_ack[0]), .r_lp_wake_req(lp_wake_req[0]), .r_pl_wake_ack(pl_wake_ack[0]), .r_lp_linkerror(lp_linkerror[0]),
        .r_pl_trainerror(pl_trainerror[0]), .r_lp_cfg(lp_cfg[0]), .r_lp_cfg_vld(lp_cfg_vld[0]), .r_pl_cfg_crd(pl_cfg_crd[0]), .r_pl_cfg(pl_cfg[0]), .r_pl_cfg_vld(pl_cfg_vld[0]),
        .r_lp_cfg_crd(lp_cfg_crd[0]), .phy_rst_n(mb_rst[0]),
        .cs_v_i(cs_go != go_q), .cs_i(cs), .ca_v_o(ca_v), .ca_o(ca_d), .irq_o(irq), .cs_v_o(), .cs_o(), .ca_v_i(1'b0), .ca_i('0), .irq_i(1'b0),
        .l_v, .l_d, .um, .lc(dm[39:0]), .cu_k(dm[42:40]), .cu_d(dm[170:43]));
    assign sb_rst[0] = rst_n;
    initial n_ca = '0;
    always @(posedge clk) if (ca_v) begin ca <= ca_d; n_ca <= n_ca + 1; end

    // ------------------------------------------------------------ HBM
    logic        k_go, k_idle;
    logic [31:0] k_due, k_rate;
    logic [31:0] w_wait, r_wait, k_blocks, k_time, k_max;
    perf_hbm #(.A_W(HAD_W)) u_hbm (.clk, .rst_n, .k_go, .k_due, .k_rate, .k_idle, .w_valid(hw_valid), .w_ready(hw_ready), .w_addr(hw_addr), .w_data(hw_data), .r_valid(hr_valid), .r_ready(hr_ready), .r_addr(hr_addr),
        .d_valid(hd_valid), .d_data(hd_data), .n_w(n_hw), .n_r(n_hr), .n_k, .w_wait, .r_wait, .k_blocks, .k_time, .k_max);

    // ------------------------------------------------------------ store of the down results: a RAM here
    localparam int LAT = 6;
    logic [511:0]          store [1 << PS_W];
    logic [LAT-1:0]        sv;
    logic [LAT-1:0][511:0] sd;
    assign pw_ready = 1'b1;
    assign pr_ready = 1'b1;
    assign pd_valid = sv[LAT-1];
    assign pd_data  = sd[LAT-1];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) sv <= '0;
        else        sv <= {sv[LAT-2:0], pr_valid};
    always_ff @(posedge clk) begin
        if (pw_valid) store[pw_addr] <= pw_data;
        sd <= {sd[LAT-2:0], pw_valid && pw_addr == pr_addr ? pw_data : store[pr_addr]};
    end

    // ------------------------------------------------------------ attention part and activation store
    typedef enum logic [1:0] {IDLE, PAUSE, PICK, WORK} st_t;
    st_t         st;
    logic [31:0] cs_mem [1 << 16];                              // {gate, expert}, token after token, layer after layer
    logic [31:0] pauses [16], k_need [16], k_pace [16];         // before every layer: its attention in cycles, what it reads from this HBM port in blocks of 4 KiB, words per 1024 cycles
    int          ly, ly_a, at, base, wait_for, due, done;
    logic        lists_free, started, any;
    logic [31:0] ch_now;
    always @(posedge load) begin $readmemh({dir, "/c.hex"}, cs_mem); $readmemh({dir, "/p.hex"}, pauses); $readmemh({dir, "/kn.hex"}, k_need); $readmemh({dir, "/kr.hex"}, k_pace); end
    assign ch_now   = cs_mem[16'(base + at)];
    assign ly_valid = rst_n && started && ly_a < int'(cfg_layers) + 1;                  // the stream runs on into the layer behind the last one
    assign ly_page  = PG_W'((ly_a % int'(cfg_wrap)) * int'(cfg_nf) * (int'(cfg_pages[0]) + int'(cfg_pages[1])));
    assign ly_res   = HM_W'((1 << HA_W) + (ly_a % int'(cfg_wrap)) * int'(cfg_nr) * int'(cfg_rwords));
    assign c_valid  = st == PICK;
    assign c_token  = TOK_W'(at / (int'(cfg_ktop) + 1));
    assign c_slot   = K_W'(at % (int'(cfg_ktop) + 1));
    assign {c_gate, c_expert} = {ch_now[31:16], ch_now[G_W-1:0]};
    assign c_last   = at == int'(cfg_tokens) * (int'(cfg_ktop) + 1) - 1;
    assign finished = started && ly == int'(cfg_layers);
    assign at_layer = 32'(ly);
    logic [TOK_W-1:0] lst [1 << E_W][$];                        // the tokens of an expert in the order of their choices
    logic [TOK_W-1:0] who [NQ][ROWS];                           // names of the rows of a lot for the words of the other channels: from the front of that list. The dispatcher takes its
                                                                // tokens from the end, so a row bears the name of another token of the lists; ref_perf.py counts in the same way
    logic [E_W-1:0]   lot_e [NQ];
    int               t_pause, t_pick, t_picked, t_lists, t_sums, t_k, f_layers;
    wire              here = c_expert >= cfg_first && c_expert < cfg_first + G_W'(cfg_nf) + G_W'(cfg_nr);
    initial begin
        f_layers = $fopen({dir, "/layers.csv"}, "w");
        $fdisplay(f_layers, "layer,pause,first_choice,last_choice,lists_free,last_sum,tokens,ring_at_choice,attention_read");
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st <= IDLE; ly <= 0; ly_a <= 0; at <= 0; base <= 0; wait_for <= 0; due <= 0; done <= 0; lists_free <= 1'b0; started <= 1'b0; any <= 1'b0; cycles <= '0;
            for (int e = 0; e < 1 << E_W; e++) lst[e].delete();
            {n_done, n_sum, t_pause, t_pick, t_picked, t_lists, t_sums, t_k, k_go, k_due, k_rate} <= '0;
        end else begin
            automatic int d = done + int'(o_valid && o_last);
            cycles <= cycles + 1;
            if (ly_valid && ly_ready) ly_a <= ly_a + 1;
            done <= d;
            if (o_valid) begin n_sum <= n_sum + 1; t_sums <= cycles; end
            if (o_valid && o_last) n_done <= n_done + 1;
            if (layer_done) begin lists_free <= 1'b1; t_lists <= cycles; end
            unique case (st)
                IDLE: if (start && !finished) begin
                    started <= 1'b1; st <= PAUSE; wait_for <= int'(pauses[0]); t_pause <= cycles;
                    k_go <= 1'b1; k_due <= k_need[0]; k_rate <= k_pace[0];
                end
                PAUSE: begin                                    // the attention is not ready before all that it reads has come
                    k_go     <= 1'b0;
                    wait_for <= wait_for - 1;
                    if (!k_go && !k_idle) t_k <= cycles;
                    if (wait_for <= 1 && !k_go && k_idle) begin st <= PICK; at <= 0; due <= 0; done <= 0; any <= 1'b0; lists_free <= 1'b0; t_pick <= cycles + 1; end
                end
                PICK: if (c_ready) begin
                    automatic logic a = any || here;
                    if (here) lst[E_W'(c_expert - cfg_first)].push_back(c_token);
                    any <= int'(c_slot) == int'(cfg_ktop) ? 1'b0 : a;
                    if (int'(c_slot) == int'(cfg_ktop) && a) due <= due + 1;
                    at <= at + 1;
                    if (c_last) begin st <= WORK; t_picked <= cycles; end
                end
                WORK: if (lists_free && d == due) begin
                    $fdisplay(f_layers, "%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d", ly, t_pause, t_pick, t_picked, t_lists, t_sums, due, ring_then, t_k);
                    $fflush(f_layers);
                    ly <= ly + 1; base <= base + int'(cfg_tokens) * (int'(cfg_ktop) + 1);
                    if (ly + 1 == int'(cfg_layers)) st <= IDLE;
                    else begin
                        st <= PAUSE; wait_for <= int'(pauses[4'(ly + 1)]); t_pause <= cycles;
                        k_go <= 1'b1; k_due <= k_need[4'(ly + 1)]; k_rate <= k_pace[4'(ly + 1)];
                    end
                end
            endcase
            if (u_disp.u_dispatch.op_valid) begin               // a lot takes the next tokens of its expert's list
                lot_e[u_disp.u_dispatch.op_q] <= u_disp.u_dispatch.op_e;
                assert (lst[u_disp.u_dispatch.op_e].size() >= int'(u_disp.u_dispatch.op_tok)) else $error("a lot of expert %0d has more tokens than have chosen it", u_disp.u_dispatch.op_e);
                for (int i = 0; i < int'(u_disp.u_dispatch.op_tok); i++) who[u_disp.u_dispatch.op_q][i] <= lst[u_disp.u_dispatch.op_e].pop_front();
            end
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ad_valid <= 1'b0;
        else        ad_valid <= as_valid;
    always_ff @(posedge clk)
        if (as_valid) for (int j = 0; j < 4; j++) ad_data[j] <= x_word(4'(ly), as_addr[LN_W +: TOK_W], {as_addr[LN_W-1:0], 2'(j)});

    // ------------------------------------------------------------ the 15 other channels: their words on the chain
    // All channels do the same at the same time. A command reaches channel c after c cycles and a word of it is c cycles on its way to this one; on
    // each lane the word that comes from further away goes first.
    typedef struct packed {logic [31:0] due; logic [Q_W-1:0] q; logic [ROW_W-1:0] row; logic [XB_W-1:0] addr; logic [71:0] data;} far_t;
    far_t        far [16][$];
    int          n_far;
    logic        mine;
    logic [5:0]  m_grp;
    assign mine  = u_strip.u_mid.g_valid && u_strip.u_mid.g_ready;
    assign m_grp = u_strip.u_mid.u_gather.x_grp;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int c = 0; c < 16; c++) far[c].delete();
            n_far = 0;
            up_v_i <= '0;
        end else begin
            up_v_i <= '0;
            if (n_far != 0)
                for (int l = 0; l < 4; l++)
                    for (int c = 12 + l; c > 0; c -= 4)
                        if (far[c].size() != 0 && far[c][0].due <= cycles) begin
                            automatic far_t w = far[c].pop_front();
                            up_v_i[l]    <= 1'b1;
                            up_q_i[l]    <= w.q;
                            up_row_i[l]  <= w.row;
                            up_addr_i[l] <= w.addr;
                            up_data_i[l] <= w.data;
                            n_far        = n_far - 1;
                            break;
                        end
            if (mine) begin
                automatic logic [Q_W-1:0]   q = u_strip.u_mid.g_q;
                automatic logic [ROW_W-1:0] r = u_strip.u_mid.g_row;
                for (int c = 1; c < NCH; c++) begin
                    automatic far_t w;
                    w.due  = cycles + 32'(2 * c);
                    w.q    = q;
                    w.row  = r;
                    w.addr = cfg_qa[q] + XB_W'({m_grp, 2'(c / 4)});
                    w.data = far_word(4'(ly), lot_e[q], who[q][r], 9'({m_grp, 4'(c)}));
                    far[c].push_back(w);
                end
                n_far = n_far + NCH - 1;
            end
        end

    // ------------------------------------------------------------ observers: every word that the lanes hand over is compared with what is in the flash
    logic [3:0]       ev_v;
    logic [3:0][26:0] lane_ev;
    logic [3:0]       f_wrong;
    logic [3:0][31:0] f_at;
    assign ev_v    = u_flash.ev_v;
    assign lane_ev = u_flash.ev;
    for (genvar p = 0; p < 4; p++) begin : lane
        logic [37:0]  orders [$];
        int           beat;
        logic [31:0]  x;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                orders.delete(); beat = 0; f_wrong[p] <= 1'b0;
            end else begin
                f_wrong[p] <= 1'b0;
                if (l_v[p]) begin
                    assert (orders.size() != 0) else $error("lane %0d: a word that nobody has ordered", p);
                    x = 32'({22'(orders[0][37:16] + 22'(beat / 64)), 2'(p), 6'(beat)});
                    if (l_d[p] != (u_nand.mem[x[MEM_LG-1:0]] ^ {16{x}} ^ u_nand.pat0)) begin f_wrong[p] <= 1'b1; f_at[p] <= x; end
                    beat = beat + 1;
                    if (beat == 64 * int'(orders[0][15:0])) begin void'(orders.pop_front()); beat = 0; end
                end
                if (dm[38]) orders.push_back(dm[37:0]);
            end
    end

    // Why no word was taken in a cycle, seen from the stage in the middle of the strip.
    typedef enum int {T_LIVE, T_RING, T_BOTH, T_DROP, T_PAD, E_NOTHING, E_LINK, E_PAGE, W_FULL, W_FULL2, W_TILE, W_HBM, W_OLD, W_CHANGE, N_WHY} why_t;
    logic [31:0] why [N_WHY];
    logic [2:0]  ss;
    logic        i_v, i_r, r_none, fin_q;
    logic [HA_W:0] ring;
    int          ring_then, bin, f_bins, f_sums, outstanding;
    logic [31:0] b_beats, b_late, b_held;                       // of the four read ports of the flash channel in the base die: beats, cycles without any beat though pages are ordered, cycles in which one waits
    logic [3:0]  dr_v, dr_r;
    assign dr_v = u_dev.r_valid;
    assign dr_r = u_dev.r_ready;
    assign ss   = u_strip.u_mid.u_stage.ss;
    assign i_v  = u_strip.u_mid.i_valid;
    assign i_r  = u_strip.u_mid.u_stage.i_ready;
    assign ring = u_strip.u_mid.u_stage.ring_wp - u_strip.u_mid.u_stage.ring_rp;
    assign r_none = dr_v == '0;
    function automatic why_t reason();
        if (i_v && i_r)
            case (ss)
                3'd2: return T_LIVE;
                3'd3: return T_RING;
                3'd4: return T_BOTH;
                3'd5: return T_DROP;
                default: return T_PAD;
            endcase
        if (!i_v) return u_strip.u_mid.u_stage.s_ptr == u_strip.u_mid.u_stage.a_ptr ? E_NOTHING : r_none ? E_PAGE : E_LINK;
        case (ss)
            3'd1: begin                                         // S_PICK: what is this group for?
                if (u_strip.u_mid.u_stage.s_rdy && !u_strip.u_mid.u_stage.s_nil)
                    return u_strip.u_mid.u_stage.s_more && !u_strip.u_mid.u_stage.ring_room ? W_FULL2 : u_strip.u_mid.u_stage.live_go ? W_CHANGE : W_TILE;
                if (!u_strip.u_mid.u_stage.s_rdy && !u_strip.u_mid.u_stage.p_rdy[u_strip.u_mid.u_stage.s_i] && (ring + (HA_W+1)'(u_strip.u_mid.u_stage.s_beats) > cfg_ring[HA_W:0])) return W_FULL;
                return W_CHANGE;
            end
            3'd2: return W_TILE;
            3'd3: return u_strip.u_mid.u_stage.w_hold ? W_OLD : W_HBM;
            3'd4: return u_strip.u_mid.u_stage.wa_room ? W_HBM : W_TILE;
            default: return W_CHANGE;                           // S_NEXT: from one part to the next
        endcase
    endfunction
    logic [3:0] o_v, o_fix, o_bad;
    for (genvar i = 0; i < 4; i++) begin : d
        assign o_v[i]   = u_dev.u_channel.u_rd.cd[i/2].dec[i%2].u_dec.o_v;
        assign o_bad[i] = u_dev.u_channel.u_rd.cd[i/2].dec[i%2].u_dec.o_uecc;
        assign o_fix[i] = u_dev.u_channel.u_rd.cd[i/2].dec[i%2].u_dec.o_ncorr != '0;
    end
    initial begin
        if (!$value$plusargs("bin=%d", bin)) bin = 4096;
        f_sums = $fopen({dir, "/sums.txt"}, "w");
        f_bins = $fopen({dir, "/bins.csv"}, "w");
        $fdisplay(f_bins, "cycle,layer,state,taken,words,live,back,ring,hw,hr,k,w_wait,r_wait,k_blocks,k_time,flits_npu,flits_dev,beats,late,held,senses,refresh,fixed,uecc,sums,%s",
            "live_only,ring_only,both,dropped,pad,nothing_ordered,link,page_late,ring_full,ring_full_more,tile,hbm,hbm_old,change");
    end
    task automatic line();
        $fwrite(f_bins, "%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d", cycles, ly, st, n_take, n_words, n_live, n_back, ring, n_hw, n_hr, n_k,
                w_wait, r_wait, k_blocks, k_time, n_flits[0], n_flits[1], b_beats, b_late, b_held, senses, n_refresh, n_fixed, n_uecc, n_sum);
        for (int i = 0; i < N_WHY; i++) $fwrite(f_bins, ",%0d", why[i]);
        $fwrite(f_bins, "\n");
    endtask
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {n_take, n_words, n_wrong, wrong, n_lost, n_refresh, n_live, n_back, m_ring, m_rows, t_first, n_fixed, n_uecc} <= '0;
            {b_beats, b_late, b_held} <= '0; ring_then <= 0; outstanding <= 0; fin_q <= 1'b0;
            for (int i = 0; i < N_WHY; i++) why[i] <= '0;
        end else begin
            automatic logic [31:0] ra = 32'(2*ROWS) - 32'(u_strip.u_a.u_res.free), rb = 32'(2*ROWS) - 32'(u_strip.u_b.u_res.free);
            automatic why_t y = reason();
            if (started) why[y] <= why[y] + 1;
            n_take  <= n_take + 32'(i_v && i_r);
            n_words <= n_words + 32'($countones(l_v));
            n_live  <= n_live + 32'(ev_tile[0]);
            n_back  <= n_back + 32'(ev_tile[1]);
            if (32'(ring) > m_ring) m_ring <= 32'(ring);
            if (ra > m_rows || rb > m_rows) m_rows <= ra > rb ? ra : rb;
            if (st == PAUSE) ring_then <= 32'(ring);
            n_wrong <= n_wrong + 32'($countones(f_wrong));
            if (n_wrong == '0) for (int p = 0; p < 4; p++) if (f_wrong[p]) wrong <= f_at[p];
            for (int p = 0; p < 4; p++) if (ev_v[p]) begin
                if (lane_ev[p][26]) n_lost <= n_lost + 1; else n_refresh <= n_refresh + 1;
            end
            b_beats <= b_beats + 32'($countones(dr_v & dr_r));
            outstanding <= outstanding + (dm[38] ? 256 * int'(dm[15:0]) : 0) - $countones(dr_v & dr_r);
            b_late  <= b_late + 32'(r_none && outstanding != 0);
            b_held  <= b_held + 32'((dr_v & ~dr_r) != '0);
            n_fixed <= n_fixed + 32'($countones(o_v & o_fix & ~o_bad));
            n_uecc  <= n_uecc  + 32'($countones(o_v & o_bad));
            if (t_first == '0 && ev_tile[0]) begin
                t_first <= cycles;
                $display("%0t tb_perf: the first word of an expert is at tile A in cycle %0d", $time, cycles);
            end
            if (o_valid) $fdisplay(f_sums, "%0d %0d %0d %0d %064h", ly, o_token, o_index, o_last, o_data);
            fin_q <= finished;
            if (started && int'(cycles) % bin == 0 || finished && !fin_q) line();
            if (finished && !fin_q) begin $fflush(f_bins); $fflush(f_sums); end
        end
    final begin $fclose(f_sums); $fclose(f_bins); $fclose(f_layers); end
endmodule
`default_nettype wire
