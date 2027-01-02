// ring_dut: the ring link under the name that its bench uses.
`timescale 1ps/1ps
`default_nettype none
module ring_dut #(
    parameter int NST = 21
) (
    input  wire            clk_e, rst_e_n, clk_m, rst_m_n,
    input  wire            e_hw_valid,
    output wire            e_hw_ready,
    input  wire  [24:0]    e_hw_addr,
    input  wire  [2047:0]  e_hw_data,
    input  wire            e_hr_valid,
    output wire            e_hr_ready,
    input  wire  [24:0]    e_hr_addr,
    output wire            e_hd_valid,
    output wire  [2047:0]  e_hd_data,
    output wire            m_hw_valid,
    input  wire            m_hw_ready,
    output wire  [24:0]    m_hw_addr,
    output wire  [2047:0]  m_hw_data,
    output wire            m_hr_valid,
    input  wire            m_hr_ready,
    output wire  [24:0]    m_hr_addr,
    input  wire            m_hd_valid,
    input  wire  [2047:0]  m_hd_data,
    output wire            up_e, up_m, e_hw_done
);
    ring_link #(.NST(NST)) u_ring (.*);
endmodule
`default_nettype wire
