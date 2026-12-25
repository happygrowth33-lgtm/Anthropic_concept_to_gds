// hbf_base_die: base die of one HBF stack without the PHYs: NCH channels that share nothing but the reference clock, the
// always-on registers, the reset pins, READY and CATTRIP.
//
// The PHY of a channel has two resets: phy_sb_rst_n for its sideband, which works from then on, and phy_mb_rst_n for its
// main band. It delivers lclk as soon as the sideband is alive, also while the main band is in reset, and not slower than
// half of refclk: the sideband words at the RDI need it, and the resets of a channel begin and end in step with it.
`default_nettype none
module hbf_base_die
    import hbf_mgt_pkg::*;
#(
    parameter int NCH        = 16,
    parameter int PL_LG      = 7,
    parameter int BLK_LG     = 10,
    parameter int LB_W       = 6,
    parameter int SPARES     = 4,
    parameter int STAGES     = 4,                       // registers on the way to the core dies and back
    parameter int RD_MO      = 64,                      // hbf_base_die_ch
    parameter int WR_MO      = 128,
    parameter int RX_AR      = 44,
    parameter int RX_AW      = 44,
    parameter int RX_W       = 168,
    parameter int IRQ_REPEAT = 65_536,
    parameter int CSR_LIMIT  = 65_536,
    parameter int SB_REPEAT  = 1_000_000,
    parameter int SB_HOLD    = 4_000_000,
    parameter int SB_LIMIT   = 8_000_000,
    parameter int T_ANSWER   = 400,                     // hbf_rst
    parameter int T_DRAIN    = 1_000_000,
    parameter int BOOT_LIMIT = 40_000_000               // hbf_aon
) (
    // pins of the stack (table 6)
    input  wire                             refclk,             // 100 to 200 MHz
    input  wire                             resetsb_n,
    input  wire                             resetbd_n,
    input  wire  [3:0]                      strap,              // sampled and readable, no other effect
    input  wire  [2:0]                      chipid,
    output logic                            ready,
    output logic                            cattrip,
    // on the die
    input  wire                             por_n,              // low until the always-on supply is good
    input  wire                             vdd_ok,             // the other supplies are good; 1 if there is no detector
    input  wire  [7:0]                      tj,                 // hottest sensor of the stack, 0.5 C per step, in refclk
    output logic [1:0]                      temp_range,         // 0 normal, 1 light throttling, 2 severe, 3 shutdown

    // PHYs: RDI of every channel in its lclk
    output logic                            phy_sb_rst_n,       // from flip-flops in refclk
    output logic [NCH-1:0]                  phy_mb_rst_n,
    input  wire  [NCH-1:0]                  lclk,
    output logic [NCH-1:0]                  r_lp_valid,
    output logic [NCH-1:0]                  r_lp_irdy,
    output logic [NCH-1:0][2047:0]          r_lp_data,
    input  wire  [NCH-1:0]                  r_pl_trdy,
    input  wire  [NCH-1:0]                  r_pl_valid,
    input  wire  [NCH-1:0][2047:0]          r_pl_data,
    input  wire  [NCH-1:0]                  r_pl_error,
    output logic [NCH-1:0][3:0]             r_lp_state_req,
    input  wire  [NCH-1:0][3:0]             r_pl_state_sts,
    input  wire  [NCH-1:0]                  r_pl_stallreq,
    output logic [NCH-1:0]                  r_lp_stallack,
    input  wire  [NCH-1:0]                  r_pl_inband_pres,
    input  wire  [NCH-1:0]                  r_pl_clk_req,
    output logic [NCH-1:0]                  r_lp_clk_ack,
    output logic [NCH-1:0]                  r_lp_wake_req,
    input  wire  [NCH-1:0]                  r_pl_wake_ack,
    output logic [NCH-1:0]                  r_lp_linkerror,
    input  wire  [NCH-1:0]                  r_pl_trainerror,
    output logic [NCH-1:0][31:0]            r_lp_cfg,
    output logic [NCH-1:0]                  r_lp_cfg_vld,
    input  wire  [NCH-1:0]                  r_pl_cfg_crd,
    input  wire  [NCH-1:0][31:0]            r_pl_cfg,
    input  wire  [NCH-1:0]                  r_pl_cfg_vld,
    output logic [NCH-1:0]                  r_lp_cfg_crd,

    // core dies of every channel in its lclk
    output logic [NCH-1:0][1:0]                     nc_valid,
    input  wire  [NCH-1:0][1:0]                     nc_ready,
    output logic [NCH-1:0][1:0][2:0]                nc_op,
    output logic [NCH-1:0][1:0][PL_LG-1:0]          nc_plane,
    output logic [NCH-1:0][1:0][PB_W+BLK_LG-1:0]    nc_row,
    output logic [NCH-1:0][1:0][2:0]                nc_lvl,
    input  wire  [NCH-1:0][1:0]                     nr_ready,
    input  wire  [NCH-1:0][(1<<PL_LG)-1:0]          np_data,
    input  wire  [NCH-1:0][(1<<PL_LG)-1:0]          np_idle,
    input  wire  [NCH-1:0][(1<<PL_LG)-1:0]          np_fail,
    output logic [NCH-1:0][1:0]                     nd_valid,
    output logic [NCH-1:0][1:0][PL_LG-1:0]          nd_plane,
    output logic [NCH-1:0][1:0][4:0]                nd_beat,
    output logic [NCH-1:0][1:0]                     nd_free,
    input  wire  [NCH-1:0][1:0]                     nq_valid,
    input  wire  [NCH-1:0][1:0][1151:0]             nq_data,
    output logic [NCH-1:0][1:0]                     ni_valid,
    output logic [NCH-1:0][1:0][PL_LG-1:0]          ni_plane,
    output logic [NCH-1:0][1:0][4:0]                ni_beat,
    output logic [NCH-1:0][1:0][1151:0]             ni_data
);
    // ------------------------------------------------------------ always-on part, in refclk
    logic                   s_por_n;                    // por_n, its end in step with refclk
    logic                   aon_rst_n, volt_ok, bd_off, vdd_held, supplies;
    logic [3:0]             s_strap;
    logic [2:0]             s_chipid;
    logic [NCH-1:0]         rq_valid, quiet, adp_on, link_on, ch_on, adp_rst_n, link_rst_n, ch_rst_n;
    logic [NCH-1:0][1:0]    rq_type;
    logic [NCH-1:0][2:0]    cause, part_rst_n;
    logic [NCH-1:0]         aq_valid, aq_we, aq_ack;
    logic [NCH-1:0][11:0]   aq_addr;
    logic [NCH-1:0][31:0]   aq_wdata;
    logic [31:0]            aq_rdata;
    logic [NCH-1:0]         run, fatal, stopped, tables_ok, awake, trip, light, shutdown, cold, lived;

    hbf_sync_rst      u_por  (.clk(refclk), .arst_n(por_n), .srst_n(1'b1), .rst_n(s_por_n));
    hbf_sync_rst      u_dip  (.clk(refclk), .arst_n(vdd_ok), .srst_n(1'b1), .rst_n(vdd_held));     // no dip is too short
    hbf_sync #(.W(1)) u_vdd  (.clk(refclk), .rst_n(s_por_n), .d(vdd_held), .q(supplies));
    hbf_sync #(.W(7)) u_pins (.clk(refclk), .rst_n(s_por_n), .d({strap, chipid}), .q({s_strap, s_chipid}));

    hbf_rst #(.NCH(NCH), .T_ANSWER(T_ANSWER), .T_DRAIN(T_DRAIN)) u_rst (.clk(refclk), .por_n(s_por_n), .resetsb_n, .resetbd_n, .volt_ok,
        .aon_rst_n, .sb_rst_n(phy_sb_rst_n), .bd_off, .rq_valid, .rq_type, .quiet, .part_rst_n, .adp_on, .link_on, .ch_on,
        .phy_rst_n(phy_mb_rst_n), .adp_rst_n, .link_rst_n, .ch_rst_n, .cause);

    hbf_aon #(.NCH(NCH), .BOOT_LIMIT(BOOT_LIMIT)) u_aon (.clk(refclk), .por_n(s_por_n), .rst_n(aon_rst_n), .vdd_ok(supplies),
        .strap(s_strap), .chipid(s_chipid), .ready, .cattrip, .temp_range,
        .rq_valid(aq_valid), .rq_we(aq_we), .rq_addr(aq_addr), .rq_wdata(aq_wdata), .rq_ack(aq_ack), .rq_rdata(aq_rdata),
        .volt_ok, .bd_off, .ch_off(~ch_on), .ch_rst_n, .cause, .run, .fatal, .stopped, .tables_ok, .awake, .ch_cattrip(trip), .light, .shutdown, .cold, .lived);

    // ------------------------------------------------------------ channels
    for (genvar c = 0; c < NCH; c++) begin : channel
        hbf_base_die_ch #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(STAGES), .RD_MO(RD_MO),
                          .WR_MO(WR_MO), .RX_AR(RX_AR), .RX_AW(RX_AW), .RX_W(RX_W), .IRQ_REPEAT(IRQ_REPEAT), .CSR_LIMIT(CSR_LIMIT), .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD),
                          .SB_LIMIT(SB_LIMIT)) u_ch (
            .refclk, .lclk(lclk[c]), .aon_rst_n, .sb_rst_n(phy_sb_rst_n),
            .adp_on(adp_on[c]), .link_on(link_on[c]), .ch_on(ch_on[c]),
            .adp_rst_n(adp_rst_n[c]), .link_rst_n(link_rst_n[c]), .ch_rst_n(ch_rst_n[c]),
            .rq_valid(rq_valid[c]), .rq_type(rq_type[c]), .quiet(quiet[c]), .part_rst_n(part_rst_n[c]),
            .aq_valid(aq_valid[c]), .aq_we(aq_we[c]), .aq_addr(aq_addr[c]), .aq_wdata(aq_wdata[c]), .aq_ack(aq_ack[c]), .aq_rdata,
            .cold(cold[c]), .lived(lived[c]), .run(run[c]), .fatal(fatal[c]), .stopped(stopped[c]), .tables_ok(tables_ok[c]), .awake(awake[c]),
            .cattrip(trip[c]), .light(light[c]), .shutdown(shutdown[c]), .tj,
            .r_lp_valid(r_lp_valid[c]), .r_lp_irdy(r_lp_irdy[c]), .r_lp_data(r_lp_data[c]), .r_pl_trdy(r_pl_trdy[c]),
            .r_pl_valid(r_pl_valid[c]), .r_pl_data(r_pl_data[c]), .r_pl_error(r_pl_error[c]),
            .r_lp_state_req(r_lp_state_req[c]), .r_pl_state_sts(r_pl_state_sts[c]),
            .r_pl_stallreq(r_pl_stallreq[c]), .r_lp_stallack(r_lp_stallack[c]), .r_pl_inband_pres(r_pl_inband_pres[c]),
            .r_pl_clk_req(r_pl_clk_req[c]), .r_lp_clk_ack(r_lp_clk_ack[c]), .r_lp_wake_req(r_lp_wake_req[c]), .r_pl_wake_ack(r_pl_wake_ack[c]),
            .r_lp_linkerror(r_lp_linkerror[c]), .r_pl_trainerror(r_pl_trainerror[c]),
            .r_lp_cfg(r_lp_cfg[c]), .r_lp_cfg_vld(r_lp_cfg_vld[c]), .r_pl_cfg_crd(r_pl_cfg_crd[c]),
            .r_pl_cfg(r_pl_cfg[c]), .r_pl_cfg_vld(r_pl_cfg_vld[c]), .r_lp_cfg_crd(r_lp_cfg_crd[c]),
            .nc_valid(nc_valid[c]), .nc_ready(nc_ready[c]), .nc_op(nc_op[c]), .nc_plane(nc_plane[c]), .nc_row(nc_row[c]), .nc_lvl(nc_lvl[c]),
            .nr_ready(nr_ready[c]), .np_data(np_data[c]), .np_idle(np_idle[c]), .np_fail(np_fail[c]),
            .nd_valid(nd_valid[c]), .nd_plane(nd_plane[c]), .nd_beat(nd_beat[c]), .nd_free(nd_free[c]), .nq_valid(nq_valid[c]), .nq_data(nq_data[c]),
            .ni_valid(ni_valid[c]), .ni_plane(ni_plane[c]), .ni_beat(ni_beat[c]), .ni_data(ni_data[c]));
    end
endmodule
`default_nettype wire
