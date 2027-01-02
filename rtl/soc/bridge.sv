// bridge: the way between the two compute dies (soc.md, section 6): two UCIe modules of 256 bytes per cycle each way.
//
//   upper module: words of the memory plane go out (brg_wtx), packets of the second plane come in (brg_srx)
//   lower module: packets go out (brg_stx), words come in (brg_wrx)
// The other die is the same circuit turned by half a turn, so its lower module faces the upper one of this die.
//
// Every item is counted by its receiver, and the count comes back in the other direction of the same module. So a full receiver stops only its own plane,
// nothing is lost when a link breaks and comes back, and each item that waits for ever because the other die was reset is reported (`lost_*`, registers).
// Adapters, PHYs and the ends of the mesh stand outside; everything here runs in the clock of the mesh. `*_rst_no` resets adapter and PHY of a module.
`default_nettype none
module bridge import brg_pkg::*, mesh_pkg::*, soc_rec_pkg::*; #(
    parameter int X_BR    = 9,
    parameter int Y_MID   = Y_MID_DEF,
    parameter int TURN_N  = TURN_N_DEF,
    parameter int TURN_S  = TURN_S_DEF,
    parameter int FAR_N   = 0,
    parameter int FAR_S   = 12,
    parameter int RXW_LG  = 6,                  // 2^RXW_LG words from the other die have a place here
    parameter int HOLD    = 256,                // cycles of reset for a module after its link was lost
    parameter int GIVE_UP = 1 << 24             // cycles without a link until the bridge says that everything for the other die is lost
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               die,
    // memory plane, [0] row TURN_N, [1] row Y_MID, [2] row TURN_S: into the mesh, out of it
    output wire  [2:0]        mi_valid,
    output wire  [2:0][MW-1:0] mi_d,
    input  wire  [2:0]        mi_ready,
    input  wire  [2:0]        mo_valid,
    input  wire  [2:0][MW-1:0] mo_d,
    output wire  [2:0]        mo_ready,
    // second plane, row Y_MID
    output wire               si_valid,
    output wire  [SW-1:0]     si_d,
    input  wire               si_ready,
    input  wire               so_valid,
    input  wire  [SW-1:0]     so_d,
    output wire               so_ready,
    // upper module
    output wire               u_rst_no,
    output wire               u_lp_valid, u_lp_irdy,
    output wire  [2047:0]     u_lp_data,
    input  wire               u_pl_trdy, u_pl_valid,
    input  wire  [2047:0]     u_pl_data,
    input  wire               u_pl_flit_cancel,
    output wire  [3:0]        u_lp_state_req,
    input  wire  [3:0]        u_pl_state_sts,
    input  wire               u_pl_stallreq,
    output wire               u_lp_stallack,
    input  wire               u_pl_inband_pres, u_pl_clk_req,
    output wire               u_lp_clk_ack, u_lp_wake_req,
    input  wire               u_pl_wake_ack, u_pl_rx_active_req,
    output wire               u_lp_rx_active_sts, u_lp_linkerror,
    // lower module
    output wire               l_rst_no,
    output wire               l_lp_valid, l_lp_irdy,
    output wire  [2047:0]     l_lp_data,
    input  wire               l_pl_trdy, l_pl_valid,
    input  wire  [2047:0]     l_pl_data,
    input  wire               l_pl_flit_cancel,
    output wire  [3:0]        l_lp_state_req,
    input  wire  [3:0]        l_pl_state_sts,
    input  wire               l_pl_stallreq,
    output wire               l_lp_stallack,
    input  wire               l_pl_inband_pres, l_pl_clk_req,
    output wire               l_lp_clk_ack, l_lp_wake_req,
    input  wire               l_pl_wake_ack, l_pl_rx_active_req,
    output wire               l_lp_rx_active_sts, l_lp_linkerror,
    // state
    output wire               lost_valid,       // one cycle per item that will not arrive: {plane: 1 the second, its header as it came out of the mesh}
    output wire  [HDR_MEM:0]  lost_d,
    output wire  [1:0]        link_up,          // [0] upper, [1] lower module: words and packets may run
    output wire               err               // an error bit is set (register +0x104)
);
    // ------------------------------------------------------------ the two modules: index 0 upper, 1 lower
    logic [1:0]            dv, dr, rv, drop, load, busy, up, dead, again, ev_lost, ev_back, ev_new;
    logic [1:0][BODY-1:0]  db, rb;
    logic [1:0][6:0]       dm, rm;
    logic [1:0][5:0]       dn, rn;
    logic [1:0][7:0]       my_got, my_taken, p_taken, p_got;
    logic [1:0][3:0]       state;
    logic                  stop;
    brg_fdi #(.HOLD(HOLD), .GIVE_UP(GIVE_UP)) u_up (.clk, .rst_n, .adp_rst_n(u_rst_no),
        .lp_valid(u_lp_valid), .lp_irdy(u_lp_irdy), .lp_data(u_lp_data), .pl_trdy(u_pl_trdy), .pl_valid(u_pl_valid), .pl_data(u_pl_data), .pl_flit_cancel(u_pl_flit_cancel),
        .lp_state_req(u_lp_state_req), .pl_state_sts(u_pl_state_sts), .pl_stallreq(u_pl_stallreq), .lp_stallack(u_lp_stallack), .pl_inband_pres(u_pl_inband_pres),
        .pl_clk_req(u_pl_clk_req), .lp_clk_ack(u_lp_clk_ack), .lp_wake_req(u_lp_wake_req), .pl_wake_ack(u_pl_wake_ack), .pl_rx_active_req(u_pl_rx_active_req),
        .lp_rx_active_sts(u_lp_rx_active_sts), .lp_linkerror(u_lp_linkerror),
        .d_valid(dv[0]), .d_ready(dr[0]), .d_body(db[0]), .d_mark(dm[0]), .d_num(dn[0]), .r_valid(rv[0]), .r_body(rb[0]), .r_mark(rm[0]), .r_num(rn[0]),
        .my_got(my_got[0]), .my_taken(my_taken[0]), .p_taken(p_taken[0]), .p_got(p_got[0]), .drop(drop[0]), .load(load[0]), .busy(busy[0]), .up(up[0]), .dead(dead[0]),
        .again(again[0]), .ev_lost(ev_lost[0]), .ev_back(ev_back[0]), .ev_new(ev_new[0]), .state(state[0]));
    brg_fdi #(.HOLD(HOLD), .GIVE_UP(GIVE_UP)) u_low (.clk, .rst_n, .adp_rst_n(l_rst_no),
        .lp_valid(l_lp_valid), .lp_irdy(l_lp_irdy), .lp_data(l_lp_data), .pl_trdy(l_pl_trdy), .pl_valid(l_pl_valid), .pl_data(l_pl_data), .pl_flit_cancel(l_pl_flit_cancel),
        .lp_state_req(l_lp_state_req), .pl_state_sts(l_pl_state_sts), .pl_stallreq(l_pl_stallreq), .lp_stallack(l_lp_stallack), .pl_inband_pres(l_pl_inband_pres),
        .pl_clk_req(l_pl_clk_req), .lp_clk_ack(l_lp_clk_ack), .lp_wake_req(l_lp_wake_req), .pl_wake_ack(l_pl_wake_ack), .pl_rx_active_req(l_pl_rx_active_req),
        .lp_rx_active_sts(l_lp_rx_active_sts), .lp_linkerror(l_lp_linkerror),
        .d_valid(dv[1]), .d_ready(dr[1]), .d_body(db[1]), .d_mark(dm[1]), .d_num(dn[1]), .r_valid(rv[1]), .r_body(rb[1]), .r_mark(rm[1]), .r_num(rn[1]),
        .my_got(my_got[1]), .my_taken(my_taken[1]), .p_taken(p_taken[1]), .p_got(p_got[1]), .drop(drop[1]), .load(load[1]), .busy(busy[1]), .up(up[1]), .dead(dead[1]),
        .again(again[1]), .ev_lost(ev_lost[1]), .ev_back(ev_back[1]), .ev_new(ev_new[1]), .state(state[1]));
    assign link_up = up;

    // ------------------------------------------------------------ upper module
    logic                back_v, quiet, lw_v, lw_ready, n_wout;
    logic [9:0]          back_place;
    logic [HDR_MEM-1:0]  lw_h;
    logic [3:0]          e_wtx;
    logic                st_we, st_re, q_we, q_re;
    logic [9:0]          st_wa, st_ra, q_wa, q_ra, q_wd, q_rd;
    logic [MW-1:0]       st_wd, st_rd;
    brg_wtx #(.LG(RXW_LG)) u_wtx (.clk, .rst_n, .stop, .mo_valid, .mo_ready, .mo_d,
        .up(up[0]), .dead(dead[0]), .drop(drop[0]), .load(load[0]), .p_got(p_got[0]), .p_taken(p_taken[0]), .busy(busy[0]),
        .d_valid(dv[0]), .d_ready(dr[0]), .d_body(db[0]), .d_mark(dm[0]), .d_num(dn[0]), .back_v, .back_place, .quiet, .lost_v(lw_v), .lost_ready(lw_ready), .lost_h(lw_h),
        .err(e_wtx), .n_word(n_wout), .st_we, .st_waddr(st_wa), .st_wdata(st_wd), .st_re, .st_raddr(st_ra), .st_rdata(st_rd),
        .q_we, .q_waddr(q_wa), .q_wdata(q_wd), .q_re, .q_raddr(q_ra), .q_rdata(q_rd));
    ram_1r1w #(.AW(10), .DW(MW)) u_store (.clk, .we(st_we), .waddr(st_wa), .wdata(st_wd), .re(st_re), .raddr(st_ra), .rdata(st_rd));       // 656 rows are used
    ram_1r1w #(.AW(10), .DW(10)) u_order (.clk, .we(q_we), .waddr(q_wa), .wdata(q_wd), .re(q_re), .raddr(q_ra), .rdata(q_rd));

    logic                x_valid, x_ready;
    logic [SW-1:0]       x_d;
    logic [1:0]          e_srx;
    logic [2:0]          rs_we, rs_re;
    logic [2:0][4:0]     rs_wa, rs_ra;
    logic [2:0][SW-1:0]  rs_wd, rs_rd;
    brg_srx #(.X_BR(X_BR), .Y_MID(Y_MID)) u_srx (.clk, .rst_n, .r_valid(rv[0]), .r_body(rb[0]), .r_mark(rm[0]), .r_num(rn[0]), .drop(drop[0]), .got(my_got[0]), .taken(my_taken[0]),
        .x_valid, .x_ready, .x_d, .back_v, .back_place, .quiet, .err(e_srx), .b_we(rs_we), .b_waddr(rs_wa), .b_wdata(rs_wd), .b_re(rs_re), .b_raddr(rs_ra), .b_rdata(rs_rd));
    for (genvar b = 0; b < 3; b++) begin : g_srx
        ram_1r1w #(.AW(5), .DW(SW)) u_ram (.clk, .we(rs_we[b]), .waddr(rs_wa[b]), .wdata(rs_wd[b]), .re(rs_re[b]), .raddr(rs_ra[b]), .rdata(rs_rd[b]));
    end

    // ------------------------------------------------------------ lower module
    logic                loc_valid, loc_ready, ack_v, ack_go, o_live, lp_v, lp_ready;
    logic [SW-1:0]       loc_d;
    logic [4:0]          ack_port, ack_place;
    logic [9:0]          o_place;
    logic [HDR_SEC-1:0]  lp_h;
    logic [1:0]          n_pout;
    logic [2:0]          ts_we, ts_re;
    logic [2:0][4:0]     ts_wa, ts_ra;
    logic [SW-1:0]       ts_wd;
    logic [2:0][SW-1:0]  ts_rd;
    brg_stx #(.Y_MID(Y_MID), .TURN_N(TURN_N), .TURN_S(TURN_S), .FAR_S(FAR_S)) u_stx (.clk, .rst_n, .so_valid, .so_ready, .so_d, .loc_valid, .loc_ready, .loc_d,
        .ack_v, .ack_go, .ack_port, .ack_place, .o_live, .o_place,
        .up(up[1]), .dead(dead[1]), .drop(drop[1]), .load(load[1]), .p_got(p_got[1]), .p_taken(p_taken[1]), .busy(busy[1]),
        .d_valid(dv[1]), .d_ready(dr[1]), .d_body(db[1]), .d_mark(dm[1]), .d_num(dn[1]), .lost_v(lp_v), .lost_ready(lp_ready), .lost_h(lp_h), .n_pkt(n_pout),
        .b_we(ts_we), .b_waddr(ts_wa), .b_wdata(ts_wd), .b_re(ts_re), .b_raddr(ts_ra), .b_rdata(ts_rd));
    for (genvar b = 0; b < 3; b++) begin : g_stx
        ram_1r1w #(.AW(5), .DW(SW)) u_ram (.clk, .we(ts_we[b]), .waddr(ts_wa[b]), .wdata(ts_wd), .re(ts_re[b]), .raddr(ts_ra[b]), .rdata(ts_rd[b]));
    end

    logic                rw_we, rw_re, t_we, t_re, n_win, n_wait;
    logic [RXW_LG-1:0]   rw_wa, rw_ra;
    logic [MW-1:0]       rw_wd, rw_rd;
    logic [9:0]          t_wa, t_ra;
    logic [11:0]         t_wd, t_rd;
    logic [2:0]          e_wrx;
    brg_wrx #(.LG(RXW_LG), .Y_MID(Y_MID), .TURN_N(TURN_N), .TURN_S(TURN_S), .FAR_N(FAR_N), .FAR_S(FAR_S)) u_wrx (.clk, .rst_n,
        .r_valid(rv[1]), .r_body(rb[1]), .r_mark(rm[1]), .r_num(rn[1]), .drop(drop[1]), .load(load[1]), .got(my_got[1]), .taken(my_taken[1]), .mi_valid, .mi_ready, .mi_d,
        .ack_v, .ack_port, .ack_place, .ack_go, .o_live, .o_place, .err(e_wrx), .n_word(n_win), .n_wait,
        .w_we(rw_we), .w_waddr(rw_wa), .w_wdata(rw_wd), .w_re(rw_re), .w_raddr(rw_ra), .w_rdata(rw_rd),
        .t_we, .t_waddr(t_wa), .t_wdata(t_wd), .t_re, .t_raddr(t_ra), .t_rdata(t_rd));
    ram_1r1w #(.AW(RXW_LG), .DW(MW)) u_words (.clk, .we(rw_we), .waddr(rw_wa), .wdata(rw_wd), .re(rw_re), .raddr(rw_ra), .rdata(rw_rd));
    ram_1r1w #(.AW(10), .DW(12))     u_table (.clk, .we(t_we), .waddr(t_wa), .wdata(t_wd), .re(t_re), .raddr(t_ra), .rdata(t_rd));

    // ------------------------------------------------------------ registers, events, losses, and what goes into the second plane
    logic              l_we, l_re;
    logic [9:0]        l_wa, l_ra;
    logic [HDR_MEM:0]  l_wd, l_rd;
    brg_regs #(.X_BR(X_BR), .Y_MID(Y_MID), .CTL_Y(Y_MID)) u_regs (.clk, .rst_n, .die, .loc_valid, .loc_ready, .loc_d, .x_valid, .x_ready, .x_d,
        .lw_v, .lw_ready, .lw_h, .lp_v, .lp_ready, .lp_h, .lost_valid, .lost_d, .si_valid, .si_ready, .si_d, .stop, .again, .up, .dead, .state, .ev_lost, .ev_back, .ev_new,
        .err_new({e_srx, e_wrx, e_wtx}), .err, .n_wout, .n_win, .n_pout, .n_wait,
        .l_we, .l_waddr(l_wa), .l_wdata(l_wd), .l_re, .l_raddr(l_ra), .l_rdata(l_rd));
    ram_1r1w #(.AW(10), .DW(HDR_MEM + 1)) u_list (.clk, .we(l_we), .waddr(l_wa), .wdata(l_wd), .re(l_re), .raddr(l_ra), .rdata(l_rd));
endmodule
`default_nettype wire
