// The exponential unit alone, flat ports for cocotb.
`default_nettype none
module tb_attn_exp import attn_pkg::*; (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [15:0]     cfg_c,
    input  wire  [5:0]      cfg_k,
    input  wire  [3:0]      n_v,
    input  wire  [179:0]    n,
    input  wire             n_j0,
    input  wire             n_msk,
    output logic [447:0]    p,              // [r*16 + t] x 7 bits
    output logic [23:0]     d,
    output logic [115:0]    den
);
    attn_exp dut (.*);
endmodule
`default_nettype wire
