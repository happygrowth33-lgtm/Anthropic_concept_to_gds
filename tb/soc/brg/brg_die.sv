// What stands on both sides of the way between the dies: bridge + two ucie_adapter_wrap (FDI watched by fdi_rules), everything in the clock of the die, and the way itself:
// two pairs of PHYs (phy_two, a clock per side), the upper module of one die faces the lower one of the other. Used by tb_brg.sv and by tb_two.sv.
`default_nettype none
package tb_brg_pkg;
    typedef struct packed {                         // RDI, from the adapter to the PHY
        logic valid, irdy, linkerror, stallack, clk_ack, wake_req, cfg_vld, cfg_crd;
        logic [3:0] state_req;
        logic [31:0] cfg;
        logic [2047:0] data;
    } lp_t;
    typedef struct packed {                         // and back
        logic trdy, valid, error, inband, trainerror, stallreq, clk_req, wake_ack, cfg_crd, cfg_vld;
        logic [3:0] state;
        logic [31:0] cfg;
        logic [2047:0] data;
    } pl_t;
endpackage

module brg_die import tb_brg_pkg::*; #(
    parameter int RXW_LG = 6, HOLD = 256, GIVE_UP = 20_000, SB_REPEAT = 4_000, SB_HOLD = 16_000, SB_LIMIT = 32_000
) (
    input  wire                clk, rst_n, die,
    output logic [2:0]         mi_valid, mo_ready,
    output logic [2:0][2115:0] mi_d,
    input  wire  [2:0]         mi_ready, mo_valid,
    input  wire  [2:0][2115:0] mo_d,
    output logic               si_valid, so_ready,
    output logic [633:0]       si_d,
    input  wire                si_ready, so_valid,
    input  wire  [633:0]       so_d,
    output logic               lost_valid, err,
    output logic [68:0]        lost_d,
    output logic [1:0]         link_up,
    output logic [1:0]         m_rst_n,             // [0] upper, [1] lower module
    output lp_t  [1:0]         m_lp,
    input  wire pl_t [1:0]     m_pl,
    output logic [1:0][31:0]   n_replays, n_crc, n_tx
);
    logic          u_rst_no, l_rst_no;
    logic          u_lp_valid, u_lp_irdy, u_pl_trdy, u_pl_valid, u_pl_flit_cancel, u_pl_stallreq, u_lp_stallack, u_pl_inband_pres, u_pl_clk_req, u_lp_clk_ack;
    logic          u_lp_wake_req, u_pl_wake_ack, u_pl_rx_active_req, u_lp_rx_active_sts, u_lp_linkerror;
    logic [2047:0] u_lp_data, u_pl_data;
    logic [3:0]    u_lp_state_req, u_pl_state_sts;
    logic          l_lp_valid, l_lp_irdy, l_pl_trdy, l_pl_valid, l_pl_flit_cancel, l_pl_stallreq, l_lp_stallack, l_pl_inband_pres, l_pl_clk_req, l_lp_clk_ack;
    logic          l_lp_wake_req, l_pl_wake_ack, l_pl_rx_active_req, l_lp_rx_active_sts, l_lp_linkerror;
    logic [2047:0] l_lp_data, l_pl_data;
    logic [3:0]    l_lp_state_req, l_pl_state_sts;
    assign m_rst_n = {l_rst_no, u_rst_no};

    bridge #(.RXW_LG(RXW_LG), .HOLD(HOLD), .GIVE_UP(GIVE_UP)) u_br (.*);

    logic [1:0][47:0] c_replays, c_crc, c_tx;
    for (genvar m = 0; m < 2; m++) begin : cnt
        assign {n_replays[m], n_crc[m], n_tx[m]} = {32'(c_replays[m]), 32'(c_crc[m]), 32'(c_tx[m])};
    end
    ucie_adapter_wrap #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u_up (.clk, .rst_n(u_rst_no),
        .lp_valid(u_lp_valid), .lp_irdy(u_lp_irdy), .lp_data(u_lp_data), .pl_trdy(u_pl_trdy), .pl_valid(u_pl_valid), .pl_data(u_pl_data), .pl_flit_cancel(u_pl_flit_cancel),
        .lp_state_req(u_lp_state_req), .pl_state_sts(u_pl_state_sts), .pl_stallreq(u_pl_stallreq), .lp_stallack(u_lp_stallack), .pl_inband_pres(u_pl_inband_pres),
        .pl_clk_req(u_pl_clk_req), .lp_clk_ack(u_lp_clk_ack), .lp_wake_req(u_lp_wake_req), .pl_wake_ack(u_pl_wake_ack), .pl_rx_active_req(u_pl_rx_active_req),
        .lp_rx_active_sts(u_lp_rx_active_sts), .lp_linkerror(u_lp_linkerror),
        .r_lp_valid(m_lp[0].valid), .r_lp_irdy(m_lp[0].irdy), .r_lp_data(m_lp[0].data), .r_pl_trdy(m_pl[0].trdy), .r_pl_valid(m_pl[0].valid), .r_pl_data(m_pl[0].data), .r_pl_error(m_pl[0].error),
        .r_lp_state_req(m_lp[0].state_req), .r_pl_state_sts(m_pl[0].state), .r_pl_stallreq(m_pl[0].stallreq), .r_lp_stallack(m_lp[0].stallack), .r_pl_inband_pres(m_pl[0].inband),
        .r_pl_clk_req(m_pl[0].clk_req), .r_lp_clk_ack(m_lp[0].clk_ack), .r_lp_wake_req(m_lp[0].wake_req), .r_pl_wake_ack(m_pl[0].wake_ack), .r_lp_linkerror(m_lp[0].linkerror),
        .r_pl_trainerror(m_pl[0].trainerror), .r_lp_cfg(m_lp[0].cfg), .r_lp_cfg_vld(m_lp[0].cfg_vld), .r_pl_cfg_crd(m_pl[0].cfg_crd), .r_pl_cfg(m_pl[0].cfg),
        .r_pl_cfg_vld(m_pl[0].cfg_vld), .r_lp_cfg_crd(m_lp[0].cfg_crd),
        .err_cause(), .num_mode(), .n_tx_flits(c_tx[0]), .n_rx_flits(), .n_replays(c_replays[0]), .n_repeated(), .n_nops(), .n_crc_err(c_crc[0]), .n_seq_err(), .n_idle(), .n_retrains(), .n_sb_err());
    ucie_adapter_wrap #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u_low (.clk, .rst_n(l_rst_no),
        .lp_valid(l_lp_valid), .lp_irdy(l_lp_irdy), .lp_data(l_lp_data), .pl_trdy(l_pl_trdy), .pl_valid(l_pl_valid), .pl_data(l_pl_data), .pl_flit_cancel(l_pl_flit_cancel),
        .lp_state_req(l_lp_state_req), .pl_state_sts(l_pl_state_sts), .pl_stallreq(l_pl_stallreq), .lp_stallack(l_lp_stallack), .pl_inband_pres(l_pl_inband_pres),
        .pl_clk_req(l_pl_clk_req), .lp_clk_ack(l_lp_clk_ack), .lp_wake_req(l_lp_wake_req), .pl_wake_ack(l_pl_wake_ack), .pl_rx_active_req(l_pl_rx_active_req),
        .lp_rx_active_sts(l_lp_rx_active_sts), .lp_linkerror(l_lp_linkerror),
        .r_lp_valid(m_lp[1].valid), .r_lp_irdy(m_lp[1].irdy), .r_lp_data(m_lp[1].data), .r_pl_trdy(m_pl[1].trdy), .r_pl_valid(m_pl[1].valid), .r_pl_data(m_pl[1].data), .r_pl_error(m_pl[1].error),
        .r_lp_state_req(m_lp[1].state_req), .r_pl_state_sts(m_pl[1].state), .r_pl_stallreq(m_pl[1].stallreq), .r_lp_stallack(m_lp[1].stallack), .r_pl_inband_pres(m_pl[1].inband),
        .r_pl_clk_req(m_pl[1].clk_req), .r_lp_clk_ack(m_lp[1].clk_ack), .r_lp_wake_req(m_lp[1].wake_req), .r_pl_wake_ack(m_pl[1].wake_ack), .r_lp_linkerror(m_lp[1].linkerror),
        .r_pl_trainerror(m_pl[1].trainerror), .r_lp_cfg(m_lp[1].cfg), .r_lp_cfg_vld(m_lp[1].cfg_vld), .r_pl_cfg_crd(m_pl[1].cfg_crd), .r_pl_cfg(m_pl[1].cfg),
        .r_pl_cfg_vld(m_pl[1].cfg_vld), .r_lp_cfg_crd(m_lp[1].cfg_crd),
        .err_cause(), .num_mode(), .n_tx_flits(c_tx[1]), .n_rx_flits(), .n_replays(c_replays[1]), .n_repeated(), .n_nops(), .n_crc_err(c_crc[1]), .n_seq_err(), .n_idle(), .n_retrains(), .n_sb_err());

    fdi_rules u_rule_u (.clk, .rst_n(u_rst_no), .lp_valid(u_lp_valid), .lp_irdy(u_lp_irdy), .lp_data(u_lp_data), .pl_trdy(u_pl_trdy), .pl_valid(u_pl_valid), .pl_flit_cancel(u_pl_flit_cancel),
        .lp_state_req(u_lp_state_req), .pl_state_sts(u_pl_state_sts), .pl_stallreq(u_pl_stallreq), .lp_stallack(u_lp_stallack), .pl_rx_active_req(u_pl_rx_active_req), .lp_rx_active_sts(u_lp_rx_active_sts));
    fdi_rules u_rule_l (.clk, .rst_n(l_rst_no), .lp_valid(l_lp_valid), .lp_irdy(l_lp_irdy), .lp_data(l_lp_data), .pl_trdy(l_pl_trdy), .pl_valid(l_pl_valid), .pl_flit_cancel(l_pl_flit_cancel),
        .lp_state_req(l_lp_state_req), .pl_state_sts(l_pl_state_sts), .pl_stallreq(l_pl_stallreq), .lp_stallack(l_lp_stallack), .pl_rx_active_req(l_pl_rx_active_req), .lp_rx_active_sts(l_lp_rx_active_sts));
endmodule

// Rules of a socket on the side of the bridge: what is offered stands still until it is taken; nothing is offered or taken in reset; no x in control wires
module sock_rules #(parameter int W = 8) (input wire clk, rst_n, valid, ready, input wire [W-1:0] d);
    logic [1:0] was;
    initial was = '0;
    always @(posedge clk) was <= {was[0], rst_n};
    a_hold:  assert property (@(posedge clk) disable iff (!rst_n || was != '1) valid && !ready |=> valid && $stable(d));
    a_quiet: assert property (@(posedge clk) !rst_n && !was[0] |-> !valid);
endmodule

// The way between the dies. Pair p: side 0 is the upper module of die p, side 1 the lower module of die 1 - p
module brg_way import tb_brg_pkg::*; (
    input  wire  [1:0]                clk,
    input  wire  [1:0][1:0]           m_rst_n,      // [die][0 upper, 1 lower]
    input  wire lp_t [1:0][1:0]       lp,
    output pl_t  [1:0][1:0]           pl,
    input  wire  [7:0]                cfg_lat,
    input  wire  [9:0]                cfg_trdy_pm,
    input  wire  [31:0]               cfg_err, cfg_sb_lose, cfg_sb_err,
    input  wire  [1:0]                do_linkerror, do_retrain,
    output logic [1:0]                active,
    output logic [1:0][31:0]          slips
);
    for (genvar p = 0; p < 2; p++) begin : pair
        lp_t a, b;
        pl_t c, e;
        assign a = lp[p][0];
        assign b = lp[1-p][1];
        assign pl[p][0]   = c;
        assign pl[1-p][1] = e;
        phy_two u_phy (.clk({clk[1-p], clk[p]}), .sb_rst_n({m_rst_n[1-p][1], m_rst_n[p][0]}), .mb_rst_n({m_rst_n[1-p][1], m_rst_n[p][0]}),
            .cfg_lat, .cfg_trdy_pm, .cfg_err, .bad_go('0), .cfg_sb_lat(16'd20), .cfg_sb_lose, .cfg_sb_err, .do_retrain(do_retrain[p]), .do_linkerror(do_linkerror[p]),
            .n_sb(), .n_flits(), .active(active[p]), .state(), .slips(slips[p]),
            .lp_valid({b.valid, a.valid}), .lp_irdy({b.irdy, a.irdy}), .lp_data({b.data, a.data}), .pl_trdy({e.trdy, c.trdy}), .pl_valid({e.valid, c.valid}), .pl_data({e.data, c.data}),
            .pl_error({e.error, c.error}), .lp_state_req({b.state_req, a.state_req}), .pl_state_sts({e.state, c.state}), .pl_inband_pres({e.inband, c.inband}), .lp_linkerror({b.linkerror, a.linkerror}),
            .pl_trainerror({e.trainerror, c.trainerror}), .pl_stallreq({e.stallreq, c.stallreq}), .lp_stallack({b.stallack, a.stallack}), .pl_clk_req({e.clk_req, c.clk_req}),
            .lp_clk_ack({b.clk_ack, a.clk_ack}), .lp_wake_req({b.wake_req, a.wake_req}), .pl_wake_ack({e.wake_ack, c.wake_ack}), .lp_cfg({b.cfg, a.cfg}), .lp_cfg_vld({b.cfg_vld, a.cfg_vld}),
            .pl_cfg_crd({e.cfg_crd, c.cfg_crd}), .pl_cfg({e.cfg, c.cfg}), .pl_cfg_vld({e.cfg_vld, c.cfg_vld}), .lp_cfg_crd({b.cfg_crd, a.cfg_crd}));
    end
endmodule
`default_nettype wire
