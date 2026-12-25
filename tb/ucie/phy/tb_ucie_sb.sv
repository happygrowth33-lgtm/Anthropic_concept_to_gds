// tb_ucie_sb: both halves of the sideband, not connected with each other
`default_nettype none
module tb_ucie_sb
    import ucie_phy_pkg::*;
(
    input  wire          clk,
    input  wire          rst_n,
    // sender
    input  wire          clock,
    output wire          clock_sent,
    input  wire          q_valid,
    input  wire  [15:0]  q_msg,
    input  wire  [15:0]  q_info,
    input  wire          q_has,
    input  wire  [63:0]  q_data,
    output wire          q_done,
    input  wire  [31:0]  a_cfg,
    input  wire          a_vld,
    output wire          a_crd,
    output wire          tx_data,
    output wire          tx_en,
    // receiver
    input  wire          rx_data,
    input  wire          rx_en,
    output wire          clock_seen,
    output wire          m_valid,
    output wire  [15:0]  m_msg,
    output wire  [15:0]  m_info,
    output wire  [63:0]  m_data,
    output wire  [31:0]  b_cfg,
    output wire          b_vld,
    input  wire          b_crd,
    output wire          err
);
    ucie_sideband_tx u_tx (.clk, .rst_n, .clock, .clock_sent, .q_valid, .q_msg, .q_info, .q_has, .q_data, .q_done,
                           .a_cfg, .a_vld, .a_crd, .tx_data, .tx_en);
    ucie_sideband_rx u_rx (.clk, .rst_n, .rx_data, .rx_en, .clock_seen, .m_valid, .m_msg, .m_info, .m_data,
                           .a_cfg(b_cfg), .a_vld(b_vld), .a_crd(b_crd), .o_err(err));

    // a message of the PHY stays until it has left
    bit seen;                                       // nothing holds before the first reset
    always_ff @(negedge rst_n) seen <= 1'b1;
    a_done: assert property (@(posedge clk) disable iff (!rst_n || !seen) q_done |-> q_valid);
    // never more than four packets without a credit
    int room;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) room <= 4;
        else        room <= room + 32'(b_crd) - 32'(b_vld && !$past(b_vld));
    a_room: assert property (@(posedge clk) disable iff (!rst_n || !seen) b_vld && !$past(b_vld) |-> room > 0);
endmodule
`default_nettype wire
