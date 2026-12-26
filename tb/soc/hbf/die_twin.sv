// die_twin: today's base die (modules old_*, made by run.py from the circuits of the repository) beside the one under test, on the same pins.
// Every output of the die has to be the same in every cycle; data count where their valid is 1. It hangs on the die by `bind`, so it sees
// exactly what the die sees. The synchronisers must not draw lots here (no HBF_CDC_RANDOM): the two dies would draw different ones.
`timescale 1ps/1ps
`default_nettype none
module die_twin
    import hbf_mgt_pkg::*;
#(
    parameter int NCH = 16, PL_LG = 7, BLK_LG = 10, LB_W = 6, SPARES = 4, STAGES = 4, RD_MO = 64, WR_MO = 128, RX_AR = 44, RX_AW = 44, RX_W = 168,
    parameter int IRQ_REPEAT = 65_536, CSR_LIMIT = 65_536, SB_REPEAT = 1_000_000, SB_HOLD = 4_000_000, SB_LIMIT = 8_000_000,
    parameter int T_ANSWER = 400, T_DRAIN = 1_000_000, BOOT_LIMIT = 40_000_000
) (
    input  wire                             refclk, resetsb_n, resetbd_n,
    input  wire  [3:0]                      strap,
    input  wire  [2:0]                      chipid,
    input  wire                             ready, cattrip, por_n, vdd_ok,
    input  wire  [7:0]                      tj,
    input  wire  [1:0]                      temp_range,
    input  wire                             phy_sb_rst_n,
    input  wire  [NCH-1:0]                  phy_mb_rst_n, lclk, r_lp_valid, r_lp_irdy,
    input  wire  [NCH-1:0][2047:0]          r_lp_data,
    input  wire  [NCH-1:0]                  r_pl_trdy, r_pl_valid,
    input  wire  [NCH-1:0][2047:0]          r_pl_data,
    input  wire  [NCH-1:0]                  r_pl_error,
    input  wire  [NCH-1:0][3:0]             r_lp_state_req, r_pl_state_sts,
    input  wire  [NCH-1:0]                  r_pl_stallreq, r_lp_stallack, r_pl_inband_pres, r_pl_clk_req, r_lp_clk_ack, r_lp_wake_req, r_pl_wake_ack,
    input  wire  [NCH-1:0]                  r_lp_linkerror, r_pl_trainerror,
    input  wire  [NCH-1:0][31:0]            r_lp_cfg,
    input  wire  [NCH-1:0]                  r_lp_cfg_vld, r_pl_cfg_crd,
    input  wire  [NCH-1:0][31:0]            r_pl_cfg,
    input  wire  [NCH-1:0]                  r_pl_cfg_vld, r_lp_cfg_crd,
    input  wire  [NCH-1:0][1:0]                     nc_valid, nc_ready,
    input  wire  [NCH-1:0][1:0][2:0]                nc_op,
    input  wire  [NCH-1:0][1:0][PL_LG-1:0]          nc_plane,
    input  wire  [NCH-1:0][1:0][PB_W+BLK_LG-1:0]    nc_row,
    input  wire  [NCH-1:0][1:0][2:0]                nc_lvl,
    input  wire  [NCH-1:0][1:0]                     nr_ready,
    input  wire  [NCH-1:0][(1<<PL_LG)-1:0]          np_data, np_idle, np_fail,
    input  wire  [NCH-1:0][1:0]                     nd_valid,
    input  wire  [NCH-1:0][1:0][PL_LG-1:0]          nd_plane,
    input  wire  [NCH-1:0][1:0][4:0]                nd_beat,
    input  wire  [NCH-1:0][1:0]                     nd_free, nq_valid,
    input  wire  [NCH-1:0][1:0][1151:0]             nq_data,
    input  wire  [NCH-1:0][1:0]                     ni_valid,
    input  wire  [NCH-1:0][1:0][PL_LG-1:0]          ni_plane,
    input  wire  [NCH-1:0][1:0][4:0]                ni_beat,
    input  wire  [NCH-1:0][1:0][1151:0]             ni_data
);
    logic o_ready, o_cattrip, o_sb;
    logic [1:0] o_range;
    logic [NCH-1:0] o_mb, o_valid, o_irdy, o_stallack, o_clk_ack, o_wake_req, o_linkerror, o_cfg_vld, o_cfg_crd;
    logic [NCH-1:0][2047:0] o_data;
    logic [NCH-1:0][3:0] o_state;
    logic [NCH-1:0][31:0] o_cfg;
    logic [NCH-1:0][1:0] oc_valid, od_valid, od_free, oi_valid;
    logic [NCH-1:0][1:0][2:0] oc_op, oc_lvl;
    logic [NCH-1:0][1:0][PL_LG-1:0] oc_plane, od_plane, oi_plane;
    logic [NCH-1:0][1:0][PB_W+BLK_LG-1:0] oc_row;
    logic [NCH-1:0][1:0][4:0] od_beat, oi_beat;
    logic [NCH-1:0][1:0][1151:0] oi_data;
    old_hbf_base_die #(.NCH(NCH), .PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(STAGES), .RD_MO(RD_MO), .WR_MO(WR_MO), .RX_AR(RX_AR),
        .RX_AW(RX_AW), .RX_W(RX_W), .IRQ_REPEAT(IRQ_REPEAT), .CSR_LIMIT(CSR_LIMIT), .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT),
        .T_ANSWER(T_ANSWER), .T_DRAIN(T_DRAIN), .BOOT_LIMIT(BOOT_LIMIT)) u_old (
        .refclk, .resetsb_n, .resetbd_n, .strap, .chipid, .ready(o_ready), .cattrip(o_cattrip), .por_n, .vdd_ok, .tj, .temp_range(o_range),
        .phy_sb_rst_n(o_sb), .phy_mb_rst_n(o_mb), .lclk, .r_lp_valid(o_valid), .r_lp_irdy(o_irdy), .r_lp_data(o_data), .r_pl_trdy, .r_pl_valid, .r_pl_data,
        .r_pl_error, .r_lp_state_req(o_state), .r_pl_state_sts, .r_pl_stallreq, .r_lp_stallack(o_stallack), .r_pl_inband_pres, .r_pl_clk_req,
        .r_lp_clk_ack(o_clk_ack), .r_lp_wake_req(o_wake_req), .r_pl_wake_ack, .r_lp_linkerror(o_linkerror), .r_pl_trainerror, .r_lp_cfg(o_cfg),
        .r_lp_cfg_vld(o_cfg_vld), .r_pl_cfg_crd, .r_pl_cfg, .r_pl_cfg_vld, .r_lp_cfg_crd(o_cfg_crd),
        .nc_valid(oc_valid), .nc_ready, .nc_op(oc_op), .nc_plane(oc_plane), .nc_row(oc_row), .nc_lvl(oc_lvl), .nr_ready, .np_data, .np_idle, .np_fail,
        .nd_valid(od_valid), .nd_plane(od_plane), .nd_beat(od_beat), .nd_free(od_free), .nq_valid, .nq_data, .ni_valid(oi_valid), .ni_plane(oi_plane),
        .ni_beat(oi_beat), .ni_data(oi_data));

    longint seen;                                       // comparisons, all channels together
    int     differ;
    bit     alone;                                      // +alone: the die under test may behave differently (a program runs that speaks to the channels)
    initial begin {seen, differ} = '0; alone = $test$plusargs("alone"); end
    // Both dies change in the same step of the simulator. Looked at 3 ps behind every edge of the channel's clock, and of the reference clock.
    task automatic say(string what);
        differ++;
        if (differ < 6) $display("%0t die_twin: %s differs from today's die", $time, what);
        if (differ == 1) $error("die_twin: the die with the processor is not the die of today");
    endtask
    for (genvar c = 0; c < NCH; c++) begin : ch
        always @(lclk[c]) if (por_n && !alone) begin
            #3ps;
            seen++;
            if ({phy_mb_rst_n[c], r_lp_valid[c], r_lp_irdy[c], r_lp_state_req[c], r_lp_stallack[c], r_lp_clk_ack[c], r_lp_wake_req[c], r_lp_linkerror[c],
                 r_lp_cfg_vld[c], r_lp_cfg_crd[c]} !=
                {o_mb[c], o_valid[c], o_irdy[c], o_state[c], o_stallack[c], o_clk_ack[c], o_wake_req[c], o_linkerror[c], o_cfg_vld[c], o_cfg_crd[c]})
                say($sformatf("channel %0d: control of the link", c));
            if (r_lp_valid[c] && r_lp_data[c] != o_data[c]) say($sformatf("channel %0d: data to the link", c));
            if (r_lp_cfg_vld[c] && r_lp_cfg[c] != o_cfg[c]) say($sformatf("channel %0d: word of the sideband", c));
            if ({nc_valid[c], nd_valid[c], nd_free[c], ni_valid[c]} != {oc_valid[c], od_valid[c], od_free[c], oi_valid[c]})
                say($sformatf("channel %0d: valid at the core dies", c));
            for (int i = 0; i < 2; i++) begin
                if (nc_valid[c][i] && {nc_op[c][i], nc_plane[c][i], nc_row[c][i], nc_lvl[c][i]} != {oc_op[c][i], oc_plane[c][i], oc_row[c][i], oc_lvl[c][i]})
                    say($sformatf("channel %0d: command to the core dies", c));
                if (nd_valid[c][i] && {nd_plane[c][i], nd_beat[c][i]} != {od_plane[c][i], od_beat[c][i]}) say($sformatf("channel %0d: read of the core dies", c));
                if (ni_valid[c][i] && {ni_plane[c][i], ni_beat[c][i], ni_data[c][i]} != {oi_plane[c][i], oi_beat[c][i], oi_data[c][i]})
                    say($sformatf("channel %0d: data to the core dies", c));
            end
        end
    end
    always @(refclk) if (por_n && !alone) begin
        #3ps;
        if ({ready, cattrip, temp_range, phy_sb_rst_n} != {o_ready, o_cattrip, o_range, o_sb}) say("a pin of the die");
    end
    final $display("die_twin: %0d comparisons, %0d differences", seen, differ);
endmodule
bind hbf_base_die die_twin #(.NCH(NCH), .PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(STAGES), .RD_MO(RD_MO), .WR_MO(WR_MO), .RX_AR(RX_AR),
    .RX_AW(RX_AW), .RX_W(RX_W), .IRQ_REPEAT(IRQ_REPEAT), .CSR_LIMIT(CSR_LIMIT), .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT),
    .T_ANSWER(T_ANSWER), .T_DRAIN(T_DRAIN), .BOOT_LIMIT(BOOT_LIMIT)) u_twin (.*);
`default_nettype wire
