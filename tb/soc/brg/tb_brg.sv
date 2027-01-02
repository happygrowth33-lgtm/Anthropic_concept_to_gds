// Two bridges back to back (brg_die.sv). The program (brg.cpp) drives the sockets of the bridges.
`default_nettype none
module tb_brg import tb_brg_pkg::*; #(
    parameter int RXW_LG = 6, HOLD = 256, GIVE_UP = 20_000, SB_REPEAT = 4_000, SB_HOLD = 16_000, SB_LIMIT = 32_000
) (
    input  wire  [1:0]                clk, rst_n,
    // sockets, [die][row 5, 6, 7], every word on whole 32-bit lanes
    output logic [1:0][2:0]           mi_valid, mo_ready,
    output logic [1:0][2:0][2143:0]   mi_d,
    input  wire  [1:0][2:0]           mi_ready, mo_valid,
    input  wire  [1:0][2:0][2143:0]   mo_d,
    output logic [1:0]                si_valid, so_ready,
    output logic [1:0][639:0]         si_d,
    input  wire  [1:0]                si_ready, so_valid,
    input  wire  [1:0][639:0]         so_d,
    output logic [1:0]                lost_valid, err,
    output logic [1:0][95:0]          lost_d,
    output logic [1:0][1:0]           link_up, m_rst_n,
    // the way between the dies; [0]: upper module of die 0 and lower one of die 1, [1]: the other pair
    input  wire  [7:0]                cfg_lat,
    input  wire  [9:0]                cfg_trdy_pm,
    input  wire  [31:0]               cfg_err, cfg_sb_lose, cfg_sb_err,
    input  wire  [1:0]                do_linkerror, do_retrain,
    output logic [1:0]                active,
    output logic [1:0][31:0]          slips,
    output logic [1:0][1:0][31:0]     n_replays, n_crc, n_tx
);
    lp_t [1:0][1:0] lp;                             // [die][0 upper, 1 lower]
    pl_t [1:0][1:0] pl;
    for (genvar d = 0; d < 2; d++) begin : side
        logic [2:0][2115:0] in, out;
        logic [633:0]       s_out;
        logic [68:0]        l_d;
        for (genvar r = 0; r < 3; r++) begin : row
            assign in[r]      = mo_d[d][r][2115:0];
            assign mi_d[d][r] = 2144'(out[r]);
            sock_rules #(2116) u_m (.clk(clk[d]), .rst_n(rst_n[d]), .valid(mi_valid[d][r]), .ready(mi_ready[d][r]), .d(out[r]));
        end
        sock_rules #(634) u_s (.clk(clk[d]), .rst_n(rst_n[d]), .valid(si_valid[d]), .ready(si_ready[d]), .d(s_out));
        assign si_d[d]   = 640'(s_out);
        assign lost_d[d] = 96'(l_d);
        brg_die #(.RXW_LG(RXW_LG), .HOLD(HOLD), .GIVE_UP(GIVE_UP), .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u (.clk(clk[d]), .rst_n(rst_n[d]), .die(1'(d)),
            .mi_valid(mi_valid[d]), .mo_ready(mo_ready[d]), .mi_d(out), .mi_ready(mi_ready[d]), .mo_valid(mo_valid[d]), .mo_d(in),
            .si_valid(si_valid[d]), .so_ready(so_ready[d]), .si_d(s_out), .si_ready(si_ready[d]), .so_valid(so_valid[d]), .so_d(so_d[d][633:0]),
            .lost_valid(lost_valid[d]), .err(err[d]), .lost_d(l_d), .link_up(link_up[d]), .m_rst_n(m_rst_n[d]), .m_lp(lp[d]), .m_pl(pl[d]),
            .n_replays(n_replays[d]), .n_crc(n_crc[d]), .n_tx(n_tx[d]));
        a_ready_in_reset: assert property (@(posedge clk[d]) !rst_n[d] && !$past(rst_n[d]) |-> !so_ready[d] && mo_ready[d] == '0);
    end
    brg_way u_way (.clk, .m_rst_n, .lp, .pl, .cfg_lat, .cfg_trdy_pm, .cfg_err, .cfg_sb_lose, .cfg_sb_err, .do_linkerror, .do_retrain, .active, .slips);
endmodule
`default_nettype wire
