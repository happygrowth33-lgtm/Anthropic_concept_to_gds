// hbf_die_band: the wires between two PHY modules (upper edge, 397 um apart) and the two strips below them (lower edge, 648 um
// apart), and the wires between the always-on part in the middle of the die and all channels, which pass from macro to macro.
// No register: the wires of the RDI are shorter than 0.5 mm, those of the reference clock have 10 ns.
//
// Two layouts: seen from the middle of the die the even macros have the middle at their right edge, the odd ones at their left
// edge; the left half of the die is the mirror image of the right half. Position 0 of m_*, f_* is the channel nearest to the
// middle; a macro takes positions 0 and 1 and hands on the others two places lower, so all macros are alike.
`default_nettype none
module hbf_die_band
    import hbf_die_pkg::*;
#(
    parameter int ODD = 0,
    parameter int FAR = 8
) (
    // [0] is the module and the strip on the left
    input  wire  [1:0]          p_lclk,
    output logic [1:0]          s_lclk,
    input  wire  [1:0][2047:0]  p_pl_data,
    output logic [1:0][2047:0]  s_pl_data,
    input  pl_t  [1:0]          p_pl,
    output pl_t  [1:0]          s_pl,
    input  wire  [1:0][2047:0]  s_lp_data,
    output logic [1:0][2047:0]  p_lp_data,
    input  lp_t  [1:0]          s_lp,
    output lp_t  [1:0]          p_lp,
    output logic [1:0]          p_sb_rst_n,
    output logic [1:0]          p_mb_rst_n,
    output all_t [1:0]          s_all,
    output logic [1:0][8:0]     s_cmd,                  // cmd_t without phy_mb_rst_n
    input  rsp_t [1:0]          s_rsp,
    // edge towards the middle of the die, edge away from it
    input  all_t                m_all,
    input  cmd_t [FAR-1:0]      m_cmd,
    output rsp_t [FAR-1:0]      m_rsp,
    output all_t                f_all,
    output cmd_t [FAR-1:0]      f_cmd,
    input  rsp_t [FAR-1:0]      f_rsp
);
    assign s_lclk    = p_lclk;
    assign s_pl_data = p_pl_data;
    assign s_pl      = p_pl;
    assign p_lp_data = s_lp_data;
    assign p_lp      = s_lp;

    assign f_all = m_all;
    assign f_cmd = {cmd_t'(0), cmd_t'(0), m_cmd[FAR-1:2]};
    assign m_rsp = {f_rsp[FAR-3:0], ODD != 0 ? {s_rsp[1], s_rsp[0]} : {s_rsp[0], s_rsp[1]}};
    for (genvar c = 0; c < 2; c++) begin : ch
        cmd_t cmd;
        assign cmd           = m_cmd[ODD != 0 ? c : 1 - c];
        assign s_all[c]      = m_all;
        assign s_cmd[c]      = cmd[8:0];
        assign p_mb_rst_n[c] = cmd.phy_mb_rst_n;
        assign p_sb_rst_n[c] = m_all.sb_rst_n;
    end
endmodule
`default_nettype wire
