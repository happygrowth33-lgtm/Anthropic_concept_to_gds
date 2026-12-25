// hbf_base_die: base die of one HBF stack without the PHYs: NCH channels that share nothing but the reference clock, the
// always-on registers, the reset pins, READY and CATTRIP.
//
// The PHY of a channel has two resets: phy_sb_rst_n for its sideband, which works from then on, and phy_mb_rst_n for its
// main band. It delivers lclk as soon as the sideband is alive, also while the main band is in reset, and not slower than
// half of refclk: the sideband words at the RDI need it, and the resets of a channel begin and end in step with it.
//
// The modules here are the macros of the layout, and what is connected here touches there (lay/die/build.py puts them together):
//   hbf_die_aon      1 x, middle of the die, below the PHYs: everything in the reference clock
//   hbf_die_band     1 x for two channels: the wires from the PHYs to the strips, and those of the always-on part
//   hbf_base_die_ch  16 x, the strip below a PHY; without the registers on the way to the core dies (STAGES = 0)
//   hbf_die_chain    these registers, 2 x STAGES macros hbf_die_pins per channel, down to the field of vertical connections
// Channels are counted from left to right, seen from above.
`default_nettype none
module hbf_base_die
    import hbf_mgt_pkg::*;
    import hbf_die_pkg::*;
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
    input  wire  [7:0]                      tj,                 // hottest sensor of the stack, 0.5 C per step, in refclk. It has to
                                                                // include the core dies: they have no other way to CATTRIP. A new
                                                                // value at least every ms. One sensor has to be at the hottest
                                                                // place: in the lowest flash die, 2 to 3 mm behind the edge at the
                                                                // compute die. At the far edge it is some 20 C colder (calculated,
                                                                // model/heat.py)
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
    localparam int LEFT = NCH / 2;                      // channels to the left of the middle of the die
    localparam int FAR  = 8;                            // positions on a side, counted from the middle
    all_t [1:0]          a_all;                         // [0] to the left, [1] to the right
    cmd_t [1:0][FAR-1:0] a_cmd;
    rsp_t [1:0][FAR-1:0] a_rsp;
    hbf_die_aon #(.NCH(NCH), .LEFT(LEFT), .FAR(FAR), .T_ANSWER(T_ANSWER), .T_DRAIN(T_DRAIN), .BOOT_LIMIT(BOOT_LIMIT)) u_aon (
        .clk(refclk), .por_n, .vdd_ok, .resetsb_n, .resetbd_n, .strap, .chipid, .tj, .ready, .cattrip, .temp_range,
        .l_all(a_all[0]), .l_cmd(a_cmd[0]), .l_rsp(a_rsp[0]), .r_all(a_all[1]), .r_cmd(a_cmd[1]), .r_rsp(a_rsp[1]));

    // ------------------------------------------------------------ channels
    logic [NCH-1:0] sb_rst_n;                           // the same signal for all, at the PHY of each channel
    assign phy_sb_rst_n = sb_rst_n[LEFT];
    for (genvar s = 0; s < 2; s++) begin : side
        localparam int N = s == 0 ? LEFT : NCH - LEFT, M = (N + 1) / 2;
        // bus at the edges of the macros, [m] between macro m-1 and macro m; nothing comes from the outer end
        all_t [M:0]          all;
        cmd_t [M:0][FAR-1:0] cmd;
        rsp_t [M:0][FAR-1:0] rsp;
        assign {all[0], cmd[0]} = {a_all[s], a_cmd[s]};
        assign a_rsp[s] = rsp[0];
        assign rsp[M]   = '0;
        for (genvar m = 0; m < M; m++) begin : pair
            logic [1:0]         s_lclk, p_lclk, p_mb, p_sb;
            logic [1:0][2047:0] p_pld, s_pld, p_lpd, s_lpd;
            pl_t  [1:0]         p_pl, s_pl;
            lp_t  [1:0]         p_lp, s_lp;
            all_t [1:0]         s_all;
            logic [1:0][8:0]    s_cmd;
            rsp_t [1:0]         s_rsp;
            hbf_die_band #(.ODD(m % 2), .FAR(FAR)) u_band (.p_lclk, .s_lclk, .p_pl_data(p_pld), .s_pl_data(s_pld), .p_pl, .s_pl, .s_lp_data(s_lpd),
                .p_lp_data(p_lpd), .s_lp, .p_lp, .p_sb_rst_n(p_sb), .p_mb_rst_n(p_mb), .s_all, .s_cmd, .s_rsp,
                .m_all(all[m]), .m_cmd(cmd[m]), .m_rsp(rsp[m]), .f_all(all[m+1]), .f_cmd(cmd[m+1]), .f_rsp(rsp[m+1]));
            for (genvar j = 0; j < 2; j++) begin : strip
                localparam int K = 2 * m + (m % 2 == 0 ? 1 - j : j);                // position from the middle
                localparam int C = s == 0 ? LEFT - 1 - K : LEFT + K;
                if (K < N) begin : ch
                    assign p_lclk[j]       = lclk[C];
                    assign phy_mb_rst_n[C] = p_mb[j];
                    assign sb_rst_n[C]     = p_sb[j];
                    assign p_pld[j]        = r_pl_data[C];
                    assign p_pl[j]         = '{trdy: r_pl_trdy[C], valid: r_pl_valid[C], error: r_pl_error[C], state_sts: r_pl_state_sts[C],
                        stallreq: r_pl_stallreq[C], inband_pres: r_pl_inband_pres[C], clk_req: r_pl_clk_req[C], wake_ack: r_pl_wake_ack[C],
                        trainerror: r_pl_trainerror[C], cfg_crd: r_pl_cfg_crd[C], cfg_vld: r_pl_cfg_vld[C], cfg: r_pl_cfg[C]};
                    assign r_lp_data[C]    = p_lpd[j];
                    assign {r_lp_valid[C], r_lp_irdy[C], r_lp_state_req[C], r_lp_stallack[C], r_lp_clk_ack[C], r_lp_wake_req[C], r_lp_linkerror[C],
                            r_lp_cfg_crd[C], r_lp_cfg_vld[C], r_lp_cfg[C]} = p_lp[j];

                    cmd_t                            cmd_s;
                    assign cmd_s = {1'b0, s_cmd[j]};
                    logic [1:0]                      pins_clk, pins_rst_n;
                    logic [1:0]                      c_valid, c_ready, r_ready, d_valid, d_free, q_valid, i_valid;
                    logic [1:0][2:0]                 c_op, c_lvl;
                    logic [1:0][PL_LG-1:0]           c_plane, d_plane, i_plane;
                    logic [1:0][PB_W+BLK_LG-1:0]     c_row;
                    logic [(1<<PL_LG)-1:0]           p_data, p_idle, p_fail;
                    logic [1:0][4:0]                 d_beat, i_beat;
                    logic [1:0][1151:0]              q_data, i_data;
                    hbf_base_die_ch #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(0), .RD_MO(RD_MO),
                                      .WR_MO(WR_MO), .RX_AR(RX_AR), .RX_AW(RX_AW), .RX_W(RX_W), .IRQ_REPEAT(IRQ_REPEAT), .CSR_LIMIT(CSR_LIMIT),
                                      .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u_ch (
                        .refclk(s_all[j].refclk), .lclk(s_lclk[j]), .aon_rst_n(s_all[j].aon_rst_n), .sb_rst_n(s_all[j].sb_rst_n),
                        .adp_on(cmd_s.adp_on), .link_on(cmd_s.link_on), .ch_on(cmd_s.ch_on), .adp_rst_n(cmd_s.adp_rst_n),
                        .link_rst_n(cmd_s.link_rst_n), .ch_rst_n(cmd_s.ch_rst_n), .aq_ack(cmd_s.aq_ack), .cold(cmd_s.cold), .lived(cmd_s.lived),
                        .rq_valid(s_rsp[j].rq_valid), .rq_type(s_rsp[j].rq_type), .quiet(s_rsp[j].quiet), .part_rst_n(s_rsp[j].part_rst_n),
                        .aq_valid(s_rsp[j].aq_valid), .aq_we(s_rsp[j].aq_we), .aq_addr(s_rsp[j].aq_addr), .aq_wdata(s_rsp[j].aq_wdata),
                        .aq_rdata(s_all[j].aq_rdata), .run(s_rsp[j].run), .fatal(s_rsp[j].fatal), .stopped(s_rsp[j].stopped), .tables_ok(s_rsp[j].tables_ok),
                        .awake(s_rsp[j].awake), .cattrip(s_rsp[j].cattrip), .light(s_rsp[j].light), .shutdown(s_rsp[j].shutdown), .tj(s_all[j].tj),
                        .r_lp_valid(s_lp[j].valid), .r_lp_irdy(s_lp[j].irdy), .r_lp_data(s_lpd[j]), .r_pl_trdy(s_pl[j].trdy),
                        .r_pl_valid(s_pl[j].valid), .r_pl_data(s_pld[j]), .r_pl_error(s_pl[j].error),
                        .r_lp_state_req(s_lp[j].state_req), .r_pl_state_sts(s_pl[j].state_sts),
                        .r_pl_stallreq(s_pl[j].stallreq), .r_lp_stallack(s_lp[j].stallack), .r_pl_inband_pres(s_pl[j].inband_pres),
                        .r_pl_clk_req(s_pl[j].clk_req), .r_lp_clk_ack(s_lp[j].clk_ack), .r_lp_wake_req(s_lp[j].wake_req), .r_pl_wake_ack(s_pl[j].wake_ack),
                        .r_lp_linkerror(s_lp[j].linkerror), .r_pl_trainerror(s_pl[j].trainerror),
                        .r_lp_cfg(s_lp[j].cfg), .r_lp_cfg_vld(s_lp[j].cfg_vld), .r_pl_cfg_crd(s_pl[j].cfg_crd),
                        .r_pl_cfg(s_pl[j].cfg), .r_pl_cfg_vld(s_pl[j].cfg_vld), .r_lp_cfg_crd(s_lp[j].cfg_crd),
                        .pins_clk, .pins_rst_n,
                        .nc_valid(c_valid), .nc_ready(c_ready), .nc_op(c_op), .nc_plane(c_plane), .nc_row(c_row), .nc_lvl(c_lvl),
                        .nr_ready(r_ready), .np_data(p_data), .np_idle(p_idle), .np_fail(p_fail),
                        .nd_valid(d_valid), .nd_plane(d_plane), .nd_beat(d_beat), .nd_free(d_free), .nq_valid(q_valid), .nq_data(q_data),
                        .ni_valid(i_valid), .ni_plane(i_plane), .ni_beat(i_beat), .ni_data(i_data));
                    hbf_die_chain #(.PL_LG(PL_LG), .ROW_W(PB_W + BLK_LG), .DAT_W(1152), .STAGES(STAGES)) u_chain (.clk(pins_clk), .rst_n(pins_rst_n),
                        .l_nc_valid(c_valid), .l_nc_ready(c_ready), .l_nc_op(c_op), .l_nc_plane(c_plane), .l_nc_row(c_row), .l_nc_lvl(c_lvl),
                        .l_nr_ready(r_ready), .l_np_data(p_data), .l_np_idle(p_idle), .l_np_fail(p_fail),
                        .l_nd_valid(d_valid), .l_nd_plane(d_plane), .l_nd_beat(d_beat), .l_nd_free(d_free), .l_nq_valid(q_valid), .l_nq_data(q_data),
                        .l_ni_valid(i_valid), .l_ni_plane(i_plane), .l_ni_beat(i_beat), .l_ni_data(i_data),
                        .nc_valid(nc_valid[C]), .nc_ready(nc_ready[C]), .nc_op(nc_op[C]), .nc_plane(nc_plane[C]), .nc_row(nc_row[C]), .nc_lvl(nc_lvl[C]),
                        .nr_ready(nr_ready[C]), .np_data(np_data[C]), .np_idle(np_idle[C]), .np_fail(np_fail[C]),
                        .nd_valid(nd_valid[C]), .nd_plane(nd_plane[C]), .nd_beat(nd_beat[C]), .nd_free(nd_free[C]), .nq_valid(nq_valid[C]), .nq_data(nq_data[C]),
                        .ni_valid(ni_valid[C]), .ni_plane(ni_plane[C]), .ni_beat(ni_beat[C]), .ni_data(ni_data[C]));
                end else begin : none                   // only in tests with an odd number of channels
                    assign {p_lclk[j], p_pld[j], p_pl[j], s_lpd[j], s_lp[j], s_rsp[j]} = '0;
                end
            end
        end
    end
endmodule
`default_nettype wire
