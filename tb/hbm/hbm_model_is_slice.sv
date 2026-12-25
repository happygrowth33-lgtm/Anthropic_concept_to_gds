// The name that tb/tb_m4.sv instantiates, filled with hbm4_slice. run.py compiles this file
// instead of tb/hbm_model.sv and hands the settings over as SLICE_* definitions.
//
// Benches that keep whole experts in HBM write them into `mem` before the start (+res=<file>);
// at the first clock edge after a reset they are copied into the cells of the device models.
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
module hbm_model
    import hbm4_pkg::*, hbm4_cfg_pkg::*;
#(
    parameter int A_W = 15
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire  [9:0]        cfg_rate,
    input  wire  [9:0]        cfg_lat,
    input  wire  [9:0]        cfg_stop_pm = 10'd0,      // no effect: refresh and turnarounds stop the ports often enough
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
    // verilator lint_off UNDRIVEN
    logic [2047:0] mem [1 << A_W];              // written by the bench, if at all
    // verilator lint_on UNDRIVEN
    for (genvar i = 0; i < `SLICE_N_PC; i++) begin : g_load
        logic loaded;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) loaded <= 1'b0;
            else if (!loaded) begin
                loaded <= 1'b1;
                if ($test$plusargs("res="))
                    for (int a = 0; a < 1 << A_W; a++)
                        if (mem[a] != '0) u_slice.g_pc[i].u_pc.put(word_key(a, HBM4_SID), mem[a][256*i +: 256]);
            end
    end
    hbm4_slice #(.A_W(A_W), .RATE(`SLICE_RATE), .PRESET(`SLICE_PRESET), .WB_LG(`SLICE_WB_LG), .N_PC(`SLICE_N_PC)) u_slice (.*);
endmodule
`default_nettype wire
