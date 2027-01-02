// Model of the clock buffer BUFGCE of a Xilinx FPGA for the simulation (CE_TYPE = SYNC, its default): CE counts as it is while the
// clock is low. Not for the build on the board, where Vivado has the real one.
`default_nettype none
module BUFGCE (
    input  wire  I,
    input  wire  CE,
    output logic O
);
    logic ce /* verilator clock_enable */;
    always_latch if (!I) ce = CE;
    assign O = I & ce;
endmodule
`default_nettype wire
