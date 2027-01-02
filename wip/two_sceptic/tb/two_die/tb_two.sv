// tb_two: both dies of one flash stack in one simulation.
//
//   compute die   expert_engine with its dispatcher and NCH strips, each from the HBM port to the PHY (strip.sv: npu_flash_end and npu_strip)
//   PHYs          phy_two: a model, with a clock for each die
//   base die      hbf_base_die with NCH channels, everything in it
//   core dies     two_dies: a model
// The rest of the compute die is made by tb/engine/tb_engine.sv, which holds the engine: HBM (a model), store of the down results, activations
// and choices from files, sums into a file. Its own model of the flash has nothing to do here.
//
// Clocks: the compute die has one for all strips; every channel of the base die gets its own from its PHY, with the same frequency (both dies have one
// reference), any phase and some jitter; the always-on part of the base die has refclk. `clk` is that of the compute die.
`timescale 1ps/1ps
`default_nettype none
module tb_two import eng_pkg::*; #(
    // base die
    parameter int NCH        = 2,
    parameter int PL_LG      = 4,
    parameter int BLK_LG     = 4,
    parameter int LB_W       = 2,
    parameter int SPARES     = 2,
    parameter int STAGES     = 0,
    parameter int T_ANSWER   = 100,             // these times as in tb/hbf_die/tb_die.sv
    parameter int T_DRAIN    = 5_000,
    parameter int BOOT_LIMIT = 200_000,
    parameter int IRQ_REPEAT = 8_192,
    parameter int CSR_LIMIT  = 4_096,
    parameter int SB_REPEAT  = 4_000,
    parameter int SB_HOLD    = 16_000,
    parameter int SB_LIMIT   = 32_000,
    // compute die
    parameter int ROWS       = 4,
    parameter int XA_W       = 9,
    parameter int PART_LG    = 5,
    parameter int HA_W       = 13,
    parameter int HAD_W      = 15,
    parameter int FIFO_LG    = 7,
    parameter int BUF_LG     = 3,
    parameter int STORE_LG   = PS_W,
    parameter int IMG_LG     = 16,              // 64-byte beats of the image of a channel
    parameter int LY_GAP     = 0                // pages of a lane between the end of a layer and the start of the next: spreads the layers over the flash
) (
    input  wire  [15:0]             ref_half, half,     // ps; half a period of the compute die and of the channels
    input  wire  [NCH-1:0][15:0]    phase,              // ps
    input  wire  [15:0]             jitter,             // ps
    output logic                    clk, refclk,
    // pins and supplies of the base die
    input  wire                     por_n, resetsb_n, resetbd_n, vdd_ok,
    input  wire  [7:0]              tj,
    output logic                    ready_pin, cattrip, phy_sb_rst_n,
    output logic [NCH-1:0]          phy_mb_rst_n,
    // compute die
    input  wire                     rst_n,
    input  wire                     cs_go,              // changes: one access through the chain of the link's registers
    input  wire  [52:0]             cs,
    output logic [31:0]             ca, n_ca,
    output logic                    irq,
    // the PHYs and the wires between them
    input  wire  [7:0]              w_lat,
    input  wire  [9:0]              w_trdy_pm,
    input  wire  [31:0]             w_err, w_sb_lose, w_sb_err,
    input  wire  [15:0]             w_sb_lat,
    input  wire  [NCH-1:0]          do_retrain, do_linkerror, bad_n, bad_d,
    output logic [NCH-1:0]          active,
    output logic [NCH-1:0][15:0]    phy_state,
    output logic [NCH-1:0][31:0]    slips,
    output logic [NCH-1:0][1:0][31:0] n_flits, n_sb,
    // core dies
    input  wire  [15:0]             f_tr,
    input  wire  [31:0]             f_tprog, f_ters, f_rber,
    input  wire  [9:0]              f_shift_pm, f_stall_pm, f_pfail_pm, // f_pfail_pm: programs and erases per 1000 that fail
    input  wire                     f_full,             // the core dies are full of a pattern, every page with its own number, and need no writing (speed runs)
    output logic [NCH-1:0][31:0]    senses,
    output logic [NCH-1:0][31:0]    n_fixed, n_uecc,    // 64-byte words in which the base die has corrected cells, and those that it could not correct
    // loading of the flash and check of what the lanes deliver
    input  wire                     img_load, wr_go,
    input  wire  [31:0]             wr_pages,
    output logic [NCH-1:0][31:0]    w_ok, w_again, w_bad, w_first, n_words, n_wrong, wrong, n_orders,
    output logic [NCH-1:0][31:0]    n_lost, n_refresh,
    // engine, see tb_engine
    input  wire                     load, start,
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
    input  wire  [9:0]              cfg_hrate, cfg_hlat, cfg_hstop, cfg_wstop,
    input  wire  [7:0]              cfg_rest,
    input  wire  [31:0]             cfg_seed, cfg_layers, cfg_tokens, cfg_lines, cfg_att, cfg_due,
    input  wire  [1:0][LN_W:0]      cfg_part,
    output logic                    ready,
    output logic [31:0]             cycles, n_done, n_sum, n_hw, n_hr, n_live, n_back, n_dn, n_up, n_cm, n_as, n_wait, t_weight, t_sum, m_rows, m_ring, m_lots
);
    // Resets are levels in silicon, but edges in a simulator: the checks count when the first ones have reached every register.
    // And with random start values a port of the bench may stand at 1 at first: tb_engine takes a rising `start` for a layer.
    logic awake;
    initial begin $assertoff; awake = 1'b0; #1ns awake = 1'b1; #49ns $asserton; end

    // ------------------------------------------------------------ clocks
    initial refclk = 1'b0;
    initial begin #1; forever #(ref_half == '0 ? 16'd2500 : ref_half) refclk = !refclk; end
    logic [15:0] h;
    assign h = half == '0 ? 16'd500 : half;
    initial begin clk = 1'b0; #1; forever begin #(h) clk = 1'b1; #(h) clk = 1'b0; end end

    logic [NCH-1:0] pclk, lclk;                         // at the PHY; what it gives to the base die: nothing while its sideband is in reset
    for (genvar c = 0; c < NCH; c++) begin : ck
        logic alive;
        int   now_j, next_j;
        initial begin
            {pclk[c], lclk[c], alive} = '0;
            now_j = 0;
            #1 #(phase[c]);
            forever begin
                next_j = jitter == '0 ? 0 : int'($urandom_range(32'(jitter)));
                #(int'(h) + next_j - now_j);
                now_j = next_j;
                pclk[c] = 1'b1; lclk[c] = alive;        // both in one step: no race between them
                #(h);
                pclk[c] = 1'b0; lclk[c] = 1'b0;
                alive = phy_sb_rst_n || !por_n;         // see tb_die.sv
            end
        end
    end

    // ------------------------------------------------------------ RDI: n_ at the compute die, d_ at the base die
    logic [NCH-1:0]         n_lp_valid, n_lp_irdy, n_lp_stallack, n_lp_clk_ack, n_lp_wake_req, n_lp_linkerror, n_lp_cfg_vld, n_lp_cfg_crd, n_pl_trdy,
                            n_pl_valid, n_pl_error, n_pl_stallreq, n_pl_inband_pres, n_pl_clk_req, n_pl_wake_ack, n_pl_trainerror, n_pl_cfg_crd, n_pl_cfg_vld,
                            n_mb_rst_n;
    logic [NCH-1:0][2047:0] n_lp_data, n_pl_data;
    logic [NCH-1:0][3:0]    n_lp_state_req, n_pl_state_sts;
    logic [NCH-1:0][31:0]   n_lp_cfg, n_pl_cfg;
    logic [NCH-1:0]         d_lp_valid, d_lp_irdy, d_lp_stallack, d_lp_clk_ack, d_lp_wake_req, d_lp_linkerror, d_lp_cfg_vld, d_lp_cfg_crd, d_pl_trdy,
                            d_pl_valid, d_pl_error, d_pl_stallreq, d_pl_inband_pres, d_pl_clk_req, d_pl_wake_ack, d_pl_trainerror, d_pl_cfg_crd, d_pl_cfg_vld;
    logic [NCH-1:0][2047:0] d_lp_data, d_pl_data;
    logic [NCH-1:0][3:0]    d_lp_state_req, d_pl_state_sts;
    logic [NCH-1:0][31:0]   d_lp_cfg, d_pl_cfg;

    // ------------------------------------------------------------ compute die
    logic [31:0] n_hbf;                                 // of the dead flash model in there
    logic [NCH-1:0][7:0] viol;
    tb_engine #(.NCH(NCH), .ROWS(ROWS), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .HAD_W(HAD_W), .FIFO_LG(FIFO_LG), .BUF_LG(BUF_LG), .MEM_LG(14),
                .STORE_LG(STORE_LG), .LY_GAP(LY_GAP)) u_eng (.clk, .rst_n, .cfg_tr(16'd100), .cfg_lat(16'd100), .cfg_rate(10'd192), .cfg_retry_pm('0), .cfg_stall_pm('0),
                .start(start && awake), .load(load && awake), .*);
    // the chain of the link's registers: one word at a time from the control processor, through the strips
    logic               go_q;
    logic [NCH:0]       s_v, a_v, s_irq;
    logic [NCH:0][52:0] s_d;
    logic [NCH:0][31:0] a_d;
    initial go_q = 1'b0;
    always @(posedge clk) go_q <= cs_go;
    assign s_v[0]     = cs_go != go_q;
    assign s_d[0]     = cs;
    assign a_v[NCH]   = 1'b0;
    assign a_d[NCH]   = '0;
    assign s_irq[NCH] = 1'b0;
    assign irq        = s_irq[0];
    initial n_ca = '0;
    always @(posedge clk) if (a_v[0]) begin ca <= a_d[0]; n_ca <= n_ca + 1; end
    for (genvar c = 0; c < NCH; c++) begin : npu
        assign {n_lp_valid[c], n_lp_irdy[c], n_lp_stallack[c], n_lp_clk_ack[c], n_lp_wake_req[c], n_lp_linkerror[c], n_lp_cfg_vld[c], n_lp_cfg_crd[c], n_mb_rst_n[c]} =
            {u_eng.dut.ch[c].u_ch.r_lp_valid, u_eng.dut.ch[c].u_ch.r_lp_irdy, u_eng.dut.ch[c].u_ch.r_lp_stallack, u_eng.dut.ch[c].u_ch.r_lp_clk_ack, u_eng.dut.ch[c].u_ch.r_lp_wake_req,
             u_eng.dut.ch[c].u_ch.r_lp_linkerror, u_eng.dut.ch[c].u_ch.r_lp_cfg_vld, u_eng.dut.ch[c].u_ch.r_lp_cfg_crd, u_eng.dut.ch[c].u_ch.phy_rst_n};
        assign n_lp_data[c]                              = u_eng.dut.ch[c].u_ch.r_lp_data;
        assign n_lp_state_req[c]                         = u_eng.dut.ch[c].u_ch.r_lp_state_req;
        assign n_lp_cfg[c]                               = u_eng.dut.ch[c].u_ch.r_lp_cfg;
        assign u_eng.dut.ch[c].u_ch.r_pl_trdy            = n_pl_trdy[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_valid           = n_pl_valid[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_data            = n_pl_data[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_error           = n_pl_error[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_state_sts       = n_pl_state_sts[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_stallreq        = n_pl_stallreq[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_inband_pres     = n_pl_inband_pres[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_clk_req         = n_pl_clk_req[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_wake_ack        = n_pl_wake_ack[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_trainerror      = n_pl_trainerror[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_cfg_crd         = n_pl_cfg_crd[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_cfg             = n_pl_cfg[c];
        assign u_eng.dut.ch[c].u_ch.r_pl_cfg_vld         = n_pl_cfg_vld[c];
        assign u_eng.dut.ch[c].u_ch.cs_v_i               = s_v[c];
        assign u_eng.dut.ch[c].u_ch.cs_i                 = s_d[c];
        assign u_eng.dut.ch[c].u_ch.ca_v_i               = a_v[c+1];
        assign u_eng.dut.ch[c].u_ch.ca_i                 = a_d[c+1];
        assign u_eng.dut.ch[c].u_ch.irq_i                = s_irq[c+1];
        assign s_v[c+1]                                  = u_eng.dut.ch[c].u_ch.cs_v_o;
        assign s_d[c+1]                                  = u_eng.dut.ch[c].u_ch.cs_o;
        assign a_v[c]                                    = u_eng.dut.ch[c].u_ch.ca_v_o;
        assign a_d[c]                                    = u_eng.dut.ch[c].u_ch.ca_o;
        assign s_irq[c]                                  = u_eng.dut.ch[c].u_ch.irq_o;

        logic [3:0]        wr_v;
        logic [3:0][128:0] wr;
        assign u_eng.dut.ch[c].u_ch.wr_v_i               = wr_v;
        assign u_eng.dut.ch[c].u_ch.wr_i                 = wr;
        flash_side #(.CH(c), .PL_LG(PL_LG), .MEM_LG(IMG_LG)) u_side (.clk, .rst_n, .load(img_load), .go(wr_go), .full(f_full), .pages(wr_pages),
            .n_ok(w_ok[c]), .n_again(w_again[c]), .n_bad(w_bad[c]), .bad(w_first[c]), .n_words(n_words[c]), .n_wrong(n_wrong[c]), .wrong(wrong[c]),
            .wr_v, .wr, .b_v(u_eng.dut.ch[c].u_ch.b_v_o), .b(u_eng.dut.ch[c].u_ch.b_o), .free(u_eng.dut.ch[c].u_ch.wr_free_o),
            .lc(u_eng.dut.ch[c].u_ch.lc), .l_v(u_eng.dut.ch[c].u_ch.l_v), .l_d(u_eng.dut.ch[c].u_ch.l_d));
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {n_lost[c], n_refresh[c], n_orders[c]} <= '0;
            else begin
                n_lost[c]    <= n_lost[c]    + 32'($countones(u_eng.dut.ch[c].u_ch.ev_fatal));
                n_refresh[c] <= n_refresh[c] + 32'($countones(u_eng.dut.ch[c].u_ch.ev_refresh));
                if (u_eng.dut.ch[c].u_ch.lc[38]) n_orders[c] <= n_orders[c] + 4 * 32'(u_eng.dut.ch[c].u_ch.lc[15:0]);
            end
    end

    // ------------------------------------------------------------ base die
    logic [NCH-1:0][1:0]    nc_valid, nc_ready, nr_ready, nd_valid, nd_free, nq_valid, ni_valid;
    logic [NCH-1:0][1:0][2:0] nc_op, nc_lvl;
    logic [NCH-1:0][1:0][PL_LG-1:0] nc_plane, nd_plane, ni_plane;
    logic [NCH-1:0][1:0][6+BLK_LG:0] nc_row;
    logic [NCH-1:0][1:0][4:0] nd_beat, ni_beat;
    logic [NCH-1:0][(1<<PL_LG)-1:0] np_data, np_idle, np_fail;
    logic [NCH-1:0][1:0][1151:0] nq_data, ni_data;
    hbf_base_die #(.NCH(NCH), .PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(STAGES), .IRQ_REPEAT(IRQ_REPEAT), .CSR_LIMIT(CSR_LIMIT),
                   .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT), .T_ANSWER(T_ANSWER), .T_DRAIN(T_DRAIN), .BOOT_LIMIT(BOOT_LIMIT)) u_die (
        .refclk, .resetsb_n, .resetbd_n, .strap('0), .chipid('0), .ready(ready_pin), .cattrip, .por_n, .vdd_ok, .tj, .temp_range(), .phy_sb_rst_n, .phy_mb_rst_n, .lclk,
        .r_lp_valid(d_lp_valid), .r_lp_irdy(d_lp_irdy), .r_lp_data(d_lp_data), .r_pl_trdy(d_pl_trdy), .r_pl_valid(d_pl_valid),
        .r_pl_data(d_pl_data), .r_pl_error(d_pl_error), .r_lp_state_req(d_lp_state_req), .r_pl_state_sts(d_pl_state_sts),
        .r_pl_stallreq(d_pl_stallreq), .r_lp_stallack(d_lp_stallack), .r_pl_inband_pres(d_pl_inband_pres),
        .r_pl_clk_req(d_pl_clk_req), .r_lp_clk_ack(d_lp_clk_ack), .r_lp_wake_req(d_lp_wake_req), .r_pl_wake_ack(d_pl_wake_ack),
        .r_lp_linkerror(d_lp_linkerror), .r_pl_trainerror(d_pl_trainerror), .r_lp_cfg(d_lp_cfg), .r_lp_cfg_vld(d_lp_cfg_vld),
        .r_pl_cfg_crd(d_pl_cfg_crd), .r_pl_cfg(d_pl_cfg), .r_pl_cfg_vld(d_pl_cfg_vld), .r_lp_cfg_crd(d_lp_cfg_crd),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .nr_ready, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data);

    // ------------------------------------------------------------ between them, and below the base die
    for (genvar c = 0; c < NCH; c++) begin : ch
        phy_two u_phy (.clk({pclk[c], clk}), .sb_rst_n({phy_sb_rst_n && por_n, rst_n}), .mb_rst_n({phy_mb_rst_n[c] && por_n, n_mb_rst_n[c]}),
            .cfg_lat(w_lat), .cfg_trdy_pm(w_trdy_pm), .cfg_err(w_err), .bad_go({bad_d[c], bad_n[c]}), .cfg_sb_lat(w_sb_lat), .cfg_sb_lose(w_sb_lose), .cfg_sb_err(w_sb_err),
            .do_retrain(do_retrain[c]), .do_linkerror(do_linkerror[c]), .n_sb(n_sb[c]), .n_flits(n_flits[c]), .active(active[c]), .state(phy_state[c]), .slips(slips[c]),
            .lp_valid({d_lp_valid[c], n_lp_valid[c]}), .lp_irdy({d_lp_irdy[c], n_lp_irdy[c]}), .lp_data({d_lp_data[c], n_lp_data[c]}),
            .pl_trdy({d_pl_trdy[c], n_pl_trdy[c]}), .pl_valid({d_pl_valid[c], n_pl_valid[c]}), .pl_data({d_pl_data[c], n_pl_data[c]}),
            .pl_error({d_pl_error[c], n_pl_error[c]}), .lp_state_req({d_lp_state_req[c], n_lp_state_req[c]}),
            .pl_state_sts({d_pl_state_sts[c], n_pl_state_sts[c]}), .pl_stallreq({d_pl_stallreq[c], n_pl_stallreq[c]}),
            .lp_stallack({d_lp_stallack[c], n_lp_stallack[c]}), .pl_inband_pres({d_pl_inband_pres[c], n_pl_inband_pres[c]}),
            .pl_clk_req({d_pl_clk_req[c], n_pl_clk_req[c]}), .lp_clk_ack({d_lp_clk_ack[c], n_lp_clk_ack[c]}),
            .lp_wake_req({d_lp_wake_req[c], n_lp_wake_req[c]}), .pl_wake_ack({d_pl_wake_ack[c], n_pl_wake_ack[c]}),
            .lp_linkerror({d_lp_linkerror[c], n_lp_linkerror[c]}), .pl_trainerror({d_pl_trainerror[c], n_pl_trainerror[c]}),
            .lp_cfg({d_lp_cfg[c], n_lp_cfg[c]}), .lp_cfg_vld({d_lp_cfg_vld[c], n_lp_cfg_vld[c]}), .pl_cfg_crd({d_pl_cfg_crd[c], n_pl_cfg_crd[c]}),
            .pl_cfg({d_pl_cfg[c], n_pl_cfg[c]}), .pl_cfg_vld({d_pl_cfg_vld[c], n_pl_cfg_vld[c]}), .lp_cfg_crd({d_lp_cfg_crd[c], n_lp_cfg_crd[c]}));
        a_clocks: assert property (@(posedge clk) disable iff (!rst_n) slips[c] == $past(slips[c])) else $error("channel %0d: the clocks of the two dies run apart", c);
        two_dies #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .NBLK((1 << LB_W) + SPARES + 1)) u_dies (
            .clk(lclk[c]), .power(vdd_ok), .cfg_full(f_full), .cfg_tr(f_tr), .cfg_tprog(f_tprog), .cfg_ters(f_ters), .cfg_rber(f_rber), .cfg_shift_pm(f_shift_pm), .cfg_stall_pm(f_stall_pm), .cfg_pfail_pm(f_pfail_pm),
            .nc_valid(nc_valid[c]), .nc_ready(nc_ready[c]), .nc_op(nc_op[c]), .nc_plane(nc_plane[c]), .nc_row(nc_row[c]), .nc_lvl(nc_lvl[c]),
            .nr_ready(nr_ready[c]), .np_data(np_data[c]), .np_idle(np_idle[c]), .np_fail(np_fail[c]), .nd_valid(nd_valid[c]), .nd_plane(nd_plane[c]),
            .nd_beat(nd_beat[c]), .nd_free(nd_free[c]), .nq_valid(nq_valid[c]), .nq_data(nq_data[c]), .ni_valid(ni_valid[c]), .ni_plane(ni_plane[c]),
            .ni_beat(ni_beat[c]), .ni_data(ni_data[c]), .senses(senses[c]));
    end

    // ------------------------------------------------------------ what the decoders of the base die say; the strips beside the middle of the die only
    logic trace;
    initial trace = $test$plusargs("boot") != 0;
    for (genvar c = 2; c < NCH; c++) begin : unseen
        assign {n_fixed[(c + NCH/2 - 1) % NCH], n_uecc[(c + NCH/2 - 1) % NCH]} = '0;
    end
    for (genvar c = 0; c < 2; c++) begin : seen
        logic [3:0] o_v, o_fix, o_bad;
        for (genvar i = 0; i < 4; i++) begin : d
            assign o_v[i]   = u_die.side[c].pair[0].strip[1].ch.u_ch.u_channel.u_rd.cd[i/2].dec[i%2].u_dec.o_v;
            assign o_bad[i] = u_die.side[c].pair[0].strip[1].ch.u_ch.u_channel.u_rd.cd[i/2].dec[i%2].u_dec.o_uecc;
            assign o_fix[i] = u_die.side[c].pair[0].strip[1].ch.u_ch.u_channel.u_rd.cd[i/2].dec[i%2].u_dec.o_ncorr != '0;
        end
        logic [31:0] fixed, uecc;
        initial {fixed, uecc} = '0;
        always @(posedge lclk[NCH/2-1+c]) begin
            fixed <= fixed + 32'($countones(o_v & o_fix & ~o_bad));
            uecc  <= uecc  + 32'($countones(o_v & o_bad));
        end
        assign n_fixed[NCH/2-1+c] = fixed;
        assign n_uecc[NCH/2-1+c]  = uecc;
        // +boot: where the time of a start goes
        logic [5:0] st_q;
        always @(posedge lclk[NCH/2-1+c]) begin
            st_q <= 6'(u_die.side[c].pair[0].strip[1].ch.u_ch.u_channel.u_boot.st);
            if (trace && st_q != 6'(u_die.side[c].pair[0].strip[1].ch.u_ch.u_channel.u_boot.st))
                $display("%0t channel %0d: start-up, state %0d of hbf_boot", $time, c, u_die.side[c].pair[0].strip[1].ch.u_ch.u_channel.u_boot.st);
        end
    end
endmodule

// Rules of RDI and FDI at both dies.
bind hbf_base_die_ch rdi_rules u_rdi_rules (.clk(lclk), .rst_n(rst_adp_n), .lp_valid(r_lp_valid), .lp_irdy(r_lp_irdy), .lp_data(r_lp_data),
    .pl_trdy(r_pl_trdy), .lp_state_req(r_lp_state_req), .pl_state_sts(r_pl_state_sts), .pl_stallreq(r_pl_stallreq), .lp_stallack(r_lp_stallack),
    .lp_cfg_vld(a_lp_cfg_vld), .pl_cfg_vld(a_pl_cfg_vld), .lp_cfg_crd(a_lp_cfg_crd), .pl_cfg(a_pl_cfg));
bind hbf_base_die_ch fdi_rules u_fdi_rules (.clk(lclk), .rst_n(rst_link_n), .lp_valid(l_valid), .lp_irdy(l_irdy), .lp_data(l_data),
    .pl_trdy(p_trdy), .pl_valid(p_valid), .pl_flit_cancel(p_cancel), .lp_state_req(f_state_req), .pl_state_sts(p_state), .pl_stallreq(p_stallreq),
    .lp_stallack(l_stallack), .pl_rx_active_req(p_rx_req), .lp_rx_active_sts(l_rx_sts));
bind npu_flash_end rdi_rules u_rdi_rules (.clk, .rst_n(adp_rst_n), .lp_valid(r_lp_valid), .lp_irdy(r_lp_irdy), .lp_data(r_lp_data),
    .pl_trdy(r_pl_trdy), .lp_state_req(r_lp_state_req), .pl_state_sts(r_pl_state_sts), .pl_stallreq(r_pl_stallreq), .lp_stallack(r_lp_stallack),
    .lp_cfg_vld(a_lp_cfg_vld), .pl_cfg_vld(a_pl_cfg_vld), .lp_cfg_crd(a_lp_cfg_crd), .pl_cfg(a_pl_cfg));
`default_nettype wire
