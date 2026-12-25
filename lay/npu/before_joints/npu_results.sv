// npu_results: the rows of results of a tile on their way to npu_mid_core.
//
// A tile cannot wait: once a group has started, its rows come. So a group starts only if there is a place for all
// rows of a full lot (y_room); two groups fit, one that comes and one that leaves.
// The kind of the row that is shown decides who may take it, in the same cycle, so it comes from a register and not from the RAM.
`default_nettype none
module npu_results import eng_pkg::*; #(parameter int ROWS = 32) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 go,             // a group starts with so many rows
    input  wire  [6:0]          tok,
    output logic                y_room,
    input  wire                 y_valid,
    input  yr_t                 y_side,
    input  wire  [3:0][7:0][57:0] y_data,
    output logic                r_valid,        // a row stands at the output of the RAM, until ready
    input  wire                 r_ready,
    output yr_t                 r_side,
    output logic [3:0][7:0][57:0] r_data
);
    localparam int LG = $clog2(ROWS) + 1;
    logic [LG:0]   free;
    logic [LG-1:0] waddr, raddr;
    logic          re;
    eng_ramq #(.LG(LG)) u_q (.clk, .rst_n, .take(go), .take_n((LG+1)'(tok)), .free, .put(y_valid), .waddr, .re, .raddr, .valid(r_valid), .ready(r_ready));
    yr_t           side;
    logic          r_kind;
    logic [(1 << LG)-1:0] kind;
    ram_1r1w #(.AW(LG), .DW($bits(yr_t) + 4*8*58)) u_rows (.clk, .we(y_valid), .waddr, .wdata({y_side, y_data}), .re, .raddr, .rdata({side, r_data}));
    always_ff @(posedge clk) begin
        if (y_valid) kind[waddr] <= y_side.kind;
        if (re)      r_kind      <= kind[raddr];
    end
    always_comb begin
        r_side      = side;
        r_side.kind = r_kind;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) y_room <= 1'b0;
        else        y_room <= free >= (LG+1)'(ROWS);
endmodule
`default_nettype wire
