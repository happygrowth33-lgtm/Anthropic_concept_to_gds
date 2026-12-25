// The name that tb/tb_m4.sv instantiates, filled with hbm4_slice. run.py compiles this file
// instead of tb/hbm_model.sv and hands the settings over as SLICE_* definitions.
`default_nettype none
`ifndef SLICE_RATE
`define SLICE_RATE 9375
`endif
`ifndef SLICE_PRESET
`define SLICE_PRESET 0
`endif
`ifndef SLICE_WB_LG
`define SLICE_WB_LG 7
`endif
`ifndef SLICE_N_PC
`define SLICE_N_PC 8
`endif
module hbm_model #(parameter int A_W = 15) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire  [9:0]        cfg_rate,
    input  wire  [9:0]        cfg_lat,
    input  wire  [9:0]        cfg_stop_pm = 10'd0,      // no effect here
    input  wire               w_valid,
    output logic              w_ready,
    input  wire  [A_W-1:0]    w_addr,
    input  wire  [2047:0]     w_data,
    input  wire               r_valid,
    output logic              r_ready,
    input  wire  [A_W-1:0]    r_addr,
    output logic              d_valid,
    output logic [2047:0]     d_data,
    output logic [31:0]       n_w, n_r
);
    logic [2047:0] mem [1 << A_W];              // tb_m4.sv loads resident experts into it; the slice does not know them
    // review: a read that is accepted while the write to the same address still waits gets the old word
    int late;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) late = 0;
        else if (r_valid && r_ready && w_valid && !w_ready && r_addr == w_addr) begin
            late = late + 1;
            if (late <= 5) $display("%0t READ BEFORE WRITE: address %0d", $time, r_addr);
        end
    final $display("reads that overtook the write to their address: %0d", late);
    hbm4_slice #(.A_W(A_W), .RATE(`SLICE_RATE), .PRESET(`SLICE_PRESET), .WB_LG(`SLICE_WB_LG), .N_PC(`SLICE_N_PC)) u_slice (.*);
endmodule
`default_nettype wire
