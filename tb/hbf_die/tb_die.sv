// tb_die: the base die with NCH channels, and for every channel a PHY model, an NPU end, core dies and a clock of its own.
// The clocks are made here; everything else comes from the test. Numbers per channel are packed, channel 0 lowest.
// The flash channel, the link core and the core dies (`core_dies`) are the real ones, models or stand-ins, as run.py wants it.
`timescale 1ps/1ps
`default_nettype none
module tb_die #(
`ifdef CONNECTED
    parameter int STACK_ID = 0,
`endif
    parameter int NCH        = 3,
    parameter int PL_LG      = 4,
    parameter int BLK_LG     = 10,
    parameter int LB_W       = 6,
    parameter int SPARES     = 4,
    parameter int AREA_LG    = 8,               // the traffic uses 2**AREA_LG pages of 4 KiB
    parameter int WR_MO      = 128,
    parameter int STAGES     = 0,               // hbf_die_chain, 4 on the die; the stand-in for the flash channel uses wires
                                                // without a valid as its settings, which only wires bring to it
    parameter int RX_AR      = 44,              // receive buffers of the link in the base die, per port
    parameter int RX_AW      = 44,
    parameter int RX_W       = 168,
    parameter int T_ANSWER   = 100,             // hbf_rst, cycles of the reference clock
    parameter int T_DRAIN    = 5_000,
    parameter int BOOT_LIMIT = 20_000,          // hbf_aon
    parameter int IRQ_REPEAT = 8_192,           // hbf_sbreg
    parameter int CSR_LIMIT  = 4_096,
    parameter int SB_REPEAT  = 4_000,           // adapters
    parameter int SB_HOLD    = 16_000,
    parameter int SB_LIMIT   = 32_000,
    parameter int REG_LIMIT  = 12_000           // hbf_sbreg_host
) (
`ifdef CONNECTED
`ifdef DISTRIBUTED
    input wire [NCH-1:0] pkg_clk,
    input  connected_pkg::req_t [NCH-1:0][3:0] req,
    output wire [NCH-1:0][3:0] take,
    output connected_pkg::rsp_t [NCH-1:0][3:0] rsp,
    input  wire [NCH-1:0][3:0] accept,
    input  wire [NCH-1:0][3:0] wr_req, wr_v,
    input  wire [NCH-1:0][3:0][66:0] wr_addr,
    input  wire [NCH-1:0][3:0][511:0] wr_payload,
    output wire [NCH-1:0][3:0] wr_take, wr_rdy, wr_done,
    output wire [NCH-1:0][3:0][25:0] wr_rsp,
`else
    input wire pkg_clk,
    input  connected_pkg::req_t [3:0] req,
    output wire [3:0] take,
    output connected_pkg::rsp_t [3:0] rsp,
    input  wire [3:0] accept,
`endif
`endif
    input  wire  [15:0]             ref_half,           // ps
    input  wire  [NCH-1:0][15:0]    l_half,
    output logic                    refclk,
    // pins and supplies
    input  wire                     por_n, resetsb_n, resetbd_n, vdd_ok,
    input  wire  [3:0]              strap,
    input  wire  [2:0]              chipid,
    input  wire  [7:0]              tj,
    output logic                    ready, cattrip,
    output logic [1:0]              temp_range,
    output logic                    phy_sb_rst_n,
    output logic [NCH-1:0]          phy_mb_rst_n,
    // NPU side
    input  wire                     h_sb_rst_n,
    input  wire  [NCH-1:0]          h_mb_rst_n, h_adp_rst_n, h_link_rst_n, h_adp_on,
    output logic [NCH-1:0]          h_ready, h_down, h_error,
    output logic [NCH-1:0][3:0]     h_state,
    output logic [NCH-1:0][2:0]     h_cause,
    output logic [NCH-1:0][6:0][31:0] h_link,           // counters of the adapter there: see npu_end
    output logic [NCH-1:0][31:0]    h_replays,
    input  wire  [NCH-1:0]          tr_on,
    input  wire  [9:0]              tr_wr_pm, tr_gap_pm, tr_stall_pm,
    input  wire  [7:0]              tr_mo,
    input  wire  [6:0]              tr_len,
    input  wire  [1:0]              tr_units,
    input  wire  [3:0]              tr_ports,
    input  wire  [NCH-1:0]          gap_clr,
    output logic [NCH-1:0][31:0]    n_rd, n_wr, n_refused, n_beats, n_lost, n_open, gap_max, n_irq,
    output logic [NCH-1:0][2:0][31:0] n_sent, n_crd,    // given to the link by the NPU; credits of the base die for it (phy_model)
    input  wire  [NCH-1:0]          dc_go,
    input  wire  [1:0]              dc_port,
    input  wire                     dc_we,
    input  wire  [35:0]             dc_addr,
    input  wire  [8:0]              dc_user,
    input  wire  [63:0]             dc_wdata,
    output logic [NCH-1:0][15:0]    dr_n, dr_lost,
    output logic [NCH-1:0][3:0]     dr_status,
    output logic [NCH-1:0][255:0]   dr_data,
    input  wire  [NCH-1:0]          sr_go,
    input  wire                     sr_we, sr_mmio, sr_wide,
    input  wire  [19:0]             sr_addr,
    input  wire  [63:0]             sr_wdata,
    output logic [NCH-1:0][15:0]    sp_n,
    output logic [NCH-1:0][2:0]     sp_status,
    output logic [NCH-1:0][63:0]    sp_data,
    output logic [NCH-1:0]          h_irq,
    // PHY model
    input  wire  [7:0]              cfg_lat,
    input  wire  [9:0]              cfg_trdy_pm,
    input  wire  [31:0]             cfg_err, cfg_sb_lose, cfg_sb_err,
    input  wire  [15:0]             cfg_sb_lat,
    input  wire                     cfg_drop_irq,
    input  wire  [NCH-1:0]          do_retrain, do_linkerror, inj_go, bad_n, bad_d,
    input  wire  [127:0]            inj_d,
    input  wire  [2:0]              inj_n,
    output logic [NCH-1:0]          active,
    output logic [NCH-1:0][15:0]    phy_state,
    output logic [NCH-1:0][31:0]    log_n,
    input  wire  [7:0]              log_ch, log_i,
    output logic [127:0]            log_q,
    // flash channels: settings (stand-in only) and state
    input  wire  [NCH-1:0]          c_irq, c_hang, c_silent, c_broken,
    input  wire                     c_unit,
    input  wire  [15:0]             c_rate, c_prog, c_lat,
    input  wire  [NCH-1:0][15:0]    c_boot,
    output logic [NCH-1:0]          s_run, s_fatal, s_en, s_in_reset, s_was_cold,
    output logic [NCH-1:0][1:0]     s_shst,
    output logic [NCH-1:0][15:0]    s_starts, s_chan, s_wrong,
    output logic [NCH-1:0][31:0]    s_reads, s_writes, s_beats, s_flushed,
    output logic [NCH-1:0][12:0][15:0] s_events
);
    initial refclk = 1'b0;
    // Resets are levels in silicon, but edges in a simulator: the checks count when the first ones have reached every register.
    initial begin $assertoff; #50ns $asserton; end
    // The test sets the periods at time 0; before that they are random like everything else. A first half of up to 65 ns would be longer
    // than the time without checks.
    initial begin #1; forever #(ref_half == '0 ? 16'd5000 : ref_half) refclk = !refclk; end

    logic [NCH-1:0]         hclk, lclk;                 // the PHY of the base die gives no clock while its sideband is in reset
    // RDI: n_ at the NPU, d_ at the base die
    logic [NCH-1:0]         n_lp_valid, n_lp_irdy, n_lp_stallack, n_lp_clk_ack, n_lp_wake_req, n_lp_linkerror, n_lp_cfg_vld,
                            n_lp_cfg_crd, n_pl_trdy, n_pl_valid, n_pl_error, n_pl_stallreq, n_pl_inband_pres, n_pl_clk_req,
                            n_pl_wake_ack, n_pl_trainerror, n_pl_cfg_crd, n_pl_cfg_vld;
    logic [NCH-1:0][2047:0] n_lp_data, n_pl_data;
    logic [NCH-1:0][3:0]    n_lp_state_req, n_pl_state_sts;
    logic [NCH-1:0][31:0]   n_lp_cfg, n_pl_cfg;
    logic [NCH-1:0]         d_lp_valid, d_lp_irdy, d_lp_stallack, d_lp_clk_ack, d_lp_wake_req, d_lp_linkerror, d_lp_cfg_vld,
                            d_lp_cfg_crd, d_pl_trdy, d_pl_valid, d_pl_error, d_pl_stallreq, d_pl_inband_pres, d_pl_clk_req,
                            d_pl_wake_ack, d_pl_trainerror, d_pl_cfg_crd, d_pl_cfg_vld;
    logic [NCH-1:0][2047:0] d_lp_data, d_pl_data;
    logic [NCH-1:0][3:0]    d_lp_state_req, d_pl_state_sts;
    logic [NCH-1:0][31:0]   d_lp_cfg, d_pl_cfg;
    // core dies
    logic [NCH-1:0][1:0]    nc_valid, nc_ready, nr_ready, nd_valid, nd_free, nq_valid, ni_valid;
    logic [NCH-1:0][1:0][2:0] nc_op, nc_lvl;
    logic [NCH-1:0][1:0][PL_LG-1:0] nc_plane, nd_plane, ni_plane;
    logic [NCH-1:0][1:0][6+BLK_LG:0] nc_row;
    logic [NCH-1:0][1:0][4:0] nd_beat, ni_beat;
    logic [NCH-1:0][(1<<PL_LG)-1:0] np_data, np_idle, np_fail;
    logic [NCH-1:0][1:0][1151:0] nq_data, ni_data;
    logic [NCH-1:0][127:0]  log_all;
    logic [NCH-1:0][1:0][31:0] n_sb, n_flits;
    assign log_q = 32'(log_ch) < NCH ? log_all[log_ch] : '0;

    hbf_base_die #(.NCH(NCH), .PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .WR_MO(WR_MO), .RX_AR(RX_AR), .RX_AW(RX_AW), .RX_W(RX_W),
                   .IRQ_REPEAT(IRQ_REPEAT), .CSR_LIMIT(CSR_LIMIT),
                   .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT), .T_ANSWER(T_ANSWER), .T_DRAIN(T_DRAIN),
                   .BOOT_LIMIT(BOOT_LIMIT), .STAGES(STAGES)) u_die (
        .refclk, .resetsb_n, .resetbd_n, .strap, .chipid, .ready, .cattrip, .por_n, .vdd_ok, .tj, .temp_range, .phy_sb_rst_n, .phy_mb_rst_n, .lclk,
        .r_lp_valid(d_lp_valid), .r_lp_irdy(d_lp_irdy), .r_lp_data(d_lp_data), .r_pl_trdy(d_pl_trdy), .r_pl_valid(d_pl_valid),
        .r_pl_data(d_pl_data), .r_pl_error(d_pl_error), .r_lp_state_req(d_lp_state_req), .r_pl_state_sts(d_pl_state_sts),
        .r_pl_stallreq(d_pl_stallreq), .r_lp_stallack(d_lp_stallack), .r_pl_inband_pres(d_pl_inband_pres),
        .r_pl_clk_req(d_pl_clk_req), .r_lp_clk_ack(d_lp_clk_ack), .r_lp_wake_req(d_lp_wake_req), .r_pl_wake_ack(d_pl_wake_ack),
        .r_lp_linkerror(d_lp_linkerror), .r_pl_trainerror(d_pl_trainerror), .r_lp_cfg(d_lp_cfg), .r_lp_cfg_vld(d_lp_cfg_vld),
        .r_pl_cfg_crd(d_pl_cfg_crd), .r_pl_cfg(d_pl_cfg), .r_pl_cfg_vld(d_pl_cfg_vld), .r_lp_cfg_crd(d_lp_cfg_crd),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .nr_ready, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data);

    for (genvar c = 0; c < NCH; c++) begin : ch

        assign h_replays[c] = h_link[c][2];
        logic alive;                                    // the clock of the base die starts and ends while it is low
        initial alive = 1'b0;
`ifdef CONNECTED
`ifdef DISTRIBUTED
        assign hclk[c] = pkg_clk[c];
        always @(negedge pkg_clk[c]) alive <= phy_sb_rst_n || !por_n;
        assign lclk[c] = pkg_clk[c] && alive;
`else
        assign hclk[c] = pkg_clk;
        always @(negedge pkg_clk) alive <= phy_sb_rst_n || !por_n;
        assign lclk[c] = pkg_clk && alive;
`endif
`else
        initial {hclk[c], lclk[c]} = '0;
        initial begin #1; forever begin
            #(l_half[c] == '0 ? 16'd500 : l_half[c]);
            hclk[c] = 1'b1; lclk[c] = alive;            // both in one step: no race between them
            #(l_half[c] == '0 ? 16'd500 : l_half[c]);
            hclk[c] = 1'b0; lclk[c] = 1'b0;
            alive = phy_sb_rst_n || !por_n;             // before power-up: resets are levels in silicon, but edges in a simulator
        end end
`endif

        phy_model u_phy (.clk(hclk[c]), .sb_rst_n({phy_sb_rst_n && por_n, h_sb_rst_n}), .mb_rst_n({phy_mb_rst_n[c] && por_n, h_mb_rst_n[c]}),
            .cfg_lat, .cfg_trdy_pm, .cfg_err, .cfg_sb_lat, .cfg_sb_lose, .cfg_sb_err, .cfg_drop_irq, .do_retrain(do_retrain[c]),
            .do_linkerror(do_linkerror[c]), .inj_go(inj_go[c]), .bad_go({bad_d[c], bad_n[c]}), .inj_d, .inj_n, .log_n(log_n[c]), .log_i,
            .log_q(log_all[c]), .n_sb(n_sb[c]),
            .n_flits(n_flits[c]), .n_crd(n_crd[c]), .active(active[c]), .state(phy_state[c]),
            .lp_valid({d_lp_valid[c], n_lp_valid[c]}), .lp_irdy({d_lp_irdy[c], n_lp_irdy[c]}), .lp_data({d_lp_data[c], n_lp_data[c]}),
            .pl_trdy({d_pl_trdy[c], n_pl_trdy[c]}), .pl_valid({d_pl_valid[c], n_pl_valid[c]}), .pl_data({d_pl_data[c], n_pl_data[c]}),
            .pl_error({d_pl_error[c], n_pl_error[c]}), .lp_state_req({d_lp_state_req[c], n_lp_state_req[c]}),
            .pl_state_sts({d_pl_state_sts[c], n_pl_state_sts[c]}), .pl_stallreq({d_pl_stallreq[c], n_pl_stallreq[c]}),
            .lp_stallack({d_lp_stallack[c], n_lp_stallack[c]}), .pl_inband_pres({d_pl_inband_pres[c], n_pl_inband_pres[c]}),
            .pl_clk_req({d_pl_clk_req[c], n_pl_clk_req[c]}), .lp_clk_ack({d_lp_clk_ack[c], n_lp_clk_ack[c]}),
            .lp_wake_req({d_lp_wake_req[c], n_lp_wake_req[c]}), .pl_wake_ack({d_pl_wake_ack[c], n_pl_wake_ack[c]}),
            .lp_linkerror({d_lp_linkerror[c], n_lp_linkerror[c]}), .pl_trainerror({d_pl_trainerror[c], n_pl_trainerror[c]}),
            .lp_cfg({d_lp_cfg[c], n_lp_cfg[c]}), .lp_cfg_vld({d_lp_cfg_vld[c], n_lp_cfg_vld[c]}),
            .pl_cfg_crd({d_pl_cfg_crd[c], n_pl_cfg_crd[c]}), .pl_cfg({d_pl_cfg[c], n_pl_cfg[c]}),
            .pl_cfg_vld({d_pl_cfg_vld[c], n_pl_cfg_vld[c]}), .lp_cfg_crd({d_lp_cfg_crd[c], n_lp_cfg_crd[c]}));

        npu_end #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT), .REG_LIMIT(REG_LIMIT), .AREA_LG(AREA_LG), .ROW_LG(PL_LG + BLK_LG)) u_npu (
`ifdef CONNECTED
`ifdef DISTRIBUTED
            .req(req[c]), .take(take[c]), .rsp(rsp[c]), .accept(accept[c]),
            .wr_req(wr_req[c]), .wr_v(wr_v[c]), .wr_addr(wr_addr[c]), .wr_payload(wr_payload[c]),
            .wr_take(wr_take[c]), .wr_rdy(wr_rdy[c]), .wr_done(wr_done[c]), .wr_rsp(wr_rsp[c]),
`else
            .req, .take, .rsp, .accept,
`endif
`endif
            .clk(hclk[c]), .chan(16'(c)), .sb_rst_n(h_sb_rst_n), .adp_rst_n(h_adp_rst_n[c]), .link_rst_n(h_link_rst_n[c]), .adp_on(h_adp_on[c]),
            .link_ready(h_ready[c]), .link_down(h_down[c]), .link_error(h_error[c]), .fdi_state(h_state[c]), .err_cause(h_cause[c]),
            .n_link(h_link[c]), .n_sent(n_sent[c]), .tr_on(tr_on[c]), .tr_wr_pm, .tr_mo, .tr_len, .tr_gap_pm, .tr_stall_pm, .tr_units, .tr_ports,
            .n_rd(n_rd[c]),
            .n_wr(n_wr[c]), .n_refused(n_refused[c]), .n_beats(n_beats[c]), .n_lost(n_lost[c]), .n_open(n_open[c]), .gap_max(gap_max[c]),
            .gap_clr(gap_clr[c]), .dc_go(dc_go[c]), .dc_port, .dc_we, .dc_addr, .dc_user, .dc_wdata, .dr_n(dr_n[c]), .dr_lost(dr_lost[c]),
            .dr_status(dr_status[c]), .dr_data(dr_data[c]), .sr_go(sr_go[c]), .sr_we, .sr_mmio, .sr_wide, .sr_addr, .sr_wdata, .sp_n(sp_n[c]),
            .sp_status(sp_status[c]), .sp_data(sp_data[c]), .irq(h_irq[c]), .n_irq(n_irq[c]),
            .r_lp_valid(n_lp_valid[c]), .r_lp_irdy(n_lp_irdy[c]), .r_lp_data(n_lp_data[c]), .r_pl_trdy(n_pl_trdy[c]),
            .r_pl_valid(n_pl_valid[c]), .r_pl_data(n_pl_data[c]), .r_pl_error(n_pl_error[c]), .r_lp_state_req(n_lp_state_req[c]),
            .r_pl_state_sts(n_pl_state_sts[c]), .r_pl_stallreq(n_pl_stallreq[c]), .r_lp_stallack(n_lp_stallack[c]),
            .r_pl_inband_pres(n_pl_inband_pres[c]), .r_pl_clk_req(n_pl_clk_req[c]), .r_lp_clk_ack(n_lp_clk_ack[c]),
            .r_lp_wake_req(n_lp_wake_req[c]), .r_pl_wake_ack(n_pl_wake_ack[c]), .r_lp_linkerror(n_lp_linkerror[c]),
            .r_pl_trainerror(n_pl_trainerror[c]), .r_lp_cfg(n_lp_cfg[c]), .r_lp_cfg_vld(n_lp_cfg_vld[c]),
            .r_pl_cfg_crd(n_pl_cfg_crd[c]), .r_pl_cfg(n_pl_cfg[c]), .r_pl_cfg_vld(n_pl_cfg_vld[c]), .r_lp_cfg_crd(n_lp_cfg_crd[c]));

        core_dies #(
`ifdef CONNECTED
            .STACK_ID(STACK_ID),
`endif
            .NCH(NCH), .CHAN(c), .PL_LG(PL_LG), .BLK_LG(BLK_LG), .NBLK((1 << LB_W) + SPARES + 1)) u_dies (
            .clk(lclk[c]), .rst_n(phy_sb_rst_n), .power(vdd_ok),
            .irq(c_irq[c]), .hang(c_hang[c]), .silent(c_silent[c]), .broken(c_broken[c]), .unit(c_unit), .rate(c_rate), .prog(c_prog), .lat(c_lat),
            .boot(c_boot[c]),
            .nc_valid(nc_valid[c]), .nc_ready(nc_ready[c]), .nc_op(nc_op[c]), .nc_plane(nc_plane[c]), .nc_row(nc_row[c]), .nc_lvl(nc_lvl[c]),
            .nr_ready(nr_ready[c]), .np_data(np_data[c]), .np_idle(np_idle[c]), .np_fail(np_fail[c]), .nd_valid(nd_valid[c]), .nd_plane(nd_plane[c]),
            .nd_beat(nd_beat[c]), .nd_free(nd_free[c]), .nq_valid(nq_valid[c]), .nq_data(nq_data[c]), .ni_valid(ni_valid[c]), .ni_plane(ni_plane[c]),
            .ni_beat(ni_beat[c]), .ni_data(ni_data[c]),
            .run(s_run[c]), .fatal(s_fatal[c]), .en(s_en[c]), .in_reset(s_in_reset[c]), .was_cold(s_was_cold[c]), .shst(s_shst[c]), .starts(s_starts[c]),
            .chan(s_chan[c]), .wrong(s_wrong[c]), .n_reads(s_reads[c]), .n_writes(s_writes[c]), .n_wbeats(s_beats[c]), .flushed(s_flushed[c]),
            .events(s_events[c]));
    end
endmodule

// Rules of RDI and FDI at the base die; they stand inside the channel, which may be a block of its own (run.py stack).
`ifndef AS_READ
bind hbf_base_die_ch rdi_rules u_rdi_rules (.clk(lclk), .rst_n(rst_adp_n), .lp_valid(r_lp_valid), .lp_irdy(r_lp_irdy), .lp_data(r_lp_data),
    .pl_trdy(r_pl_trdy), .lp_state_req(r_lp_state_req), .pl_state_sts(r_pl_state_sts), .pl_stallreq(r_pl_stallreq), .lp_stallack(r_lp_stallack),
    .lp_cfg_vld(a_lp_cfg_vld), .pl_cfg_vld(a_pl_cfg_vld), .lp_cfg_crd(a_lp_cfg_crd), .pl_cfg(a_pl_cfg));
bind hbf_base_die_ch fdi_rules u_fdi_rules (.clk(lclk), .rst_n(rst_link_n), .lp_valid(l_valid), .lp_irdy(l_irdy), .lp_data(l_data),
    .pl_trdy(p_trdy), .pl_valid(p_valid), .pl_flit_cancel(p_cancel), .lp_state_req(f_state_req), .pl_state_sts(p_state), .pl_stallreq(p_stallreq),
    .lp_stallack(l_stallack), .pl_rx_active_req(p_rx_req), .lp_rx_active_sts(l_rx_sts));
`endif
`default_nettype wire
