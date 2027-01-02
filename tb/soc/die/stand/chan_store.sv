// Stand-in of chan_store: the down results of one channel in a memory of its own instead of its HBM port. Behaves like the store of tb/engine/tb_engine.sv.
`default_nettype none
module chan_store import eng_pkg::*; #(
    parameter int A_W = 25,
    parameter int LAT = 6
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [4:0]          cfg_gd,
    input  wire  [A_W-1:0]      base,
    input  wire                 pw_valid,
    output wire                 pw_ready,
    input  wire  [PS_W-1:0]     pw_addr,
    input  wire  [511:0]        pw_data,
    input  wire                 pr_valid,
    output wire                 pr_ready,
    input  wire  [PS_W-1:0]     pr_addr,
    output logic                pd_valid,
    output logic [511:0]        pd_data,
    output wire                 cw_valid,
    input  wire                 cw_ready,
    output wire  [A_W-1:0]      cw_addr,
    output wire  [2047:0]       cw_data,
    output wire                 cr_valid,
    input  wire                 cr_ready,
    output wire  [A_W-1:0]      cr_addr,
    input  wire                 cd_valid,
    input  wire  [2047:0]       cd_data,
    output wire                 ev_fill
);
    assign {cw_valid, cw_addr, cw_data, cr_valid, cr_addr} = '0;
    assign ev_fill = 1'b0;
    assign {pw_ready, pr_ready} = '1;
    logic [511:0]          mem [int unsigned];
    logic [LAT-2:0]        v;
    logic [LAT-2:0][511:0] d;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {pd_valid, v} <= '0;
        else        {pd_valid, v} <= {v, pr_valid};
    always @(posedge clk) begin
        if (pw_valid) mem[32'(pw_addr)] = pw_data;                      // a read in the same cycle sees it
        {pd_data, d} <= {d, mem.exists(32'(pr_addr)) ? mem[32'(pr_addr)] : 512'd0};
    end
endmodule
`default_nettype wire
