// router_unit: router_top4 and expert_lists with their memories.
//
// A package has one router core and, for each flash stack, one set of lists; this is the pair
// for a package with one stack.
`default_nettype none
module router_unit #(
    parameter int EXPERTS = 384,
    parameter int TOK_W   = 10,
    parameter int ROWS    = 32,
    localparam int E_W    = $clog2(EXPERTS)
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire  signed [5:0]           cfg_exp_i,
    input  wire                         cfg_bf16,
    input  wire  [E_W-1:0]              cfg_first,
    input  wire  [E_W-1:0]              cfg_last,
    input  wire                         bw_en,          // loading of the biases
    input  wire  [E_W-4:0]              bw_addr,
    input  wire  [7:0][23:0]            bw_data,
    input  wire                         l_valid,
    output logic                        l_ready,
    input  wire  [7:0][51:0]            l_data,
    input  wire                         l_last,
    output logic                        t_valid,
    input  wire                         t_ready,
    output logic [E_W-1:0]              t_expert,
    output logic                        t_none,
    output logic [$clog2(ROWS)-1:0]     t_row,
    output logic [TOK_W-1:0]            t_token,
    output logic [15:0]                 t_gate,
    output logic                        t_last,
    output logic                        t_more,
    output logic                        t_end
);
    localparam int I_W = TOK_W + 2, X_W = 2*I_W + TOK_W + 1;
    logic                   b_re, r_valid, r_ready, r_last, x_we, x_re, n_we, g_we, e_re;
    logic [E_W-4:0]         b_raddr;
    logic [7:0][23:0]       b_rdata;
    logic [TOK_W-1:0]       r_token;
    logic [1:0]             r_slot;
    logic [E_W-1:0]         r_expert;
    logic [15:0]            r_gate, g_wdata, g_rdata;
    logic [E_W:0]           x_waddr, x_raddr;
    logic [X_W-1:0]         x_wdata, x_rdata;
    logic [I_W:0]           n_waddr, g_waddr, e_raddr;
    logic [I_W-1:0]         n_wdata, n_rdata;
    router_top4 #(.EXPERTS(EXPERTS), .TOK_W(TOK_W)) u_core (.*);
    expert_lists #(.EXPERTS(EXPERTS), .TOK_W(TOK_W), .ROWS(ROWS)) u_lists (.*);
    ram_1r1w #(.AW(E_W-3), .DW(192)) u_bias (.clk, .we(bw_en), .waddr(bw_addr), .wdata(bw_data), .re(b_re), .raddr(b_raddr), .rdata(b_rdata));
    ram_1r1w #(.AW(E_W+1), .DW(X_W)) u_table (.clk, .we(x_we), .waddr(x_waddr), .wdata(x_wdata), .re(x_re), .raddr(x_raddr), .rdata(x_rdata));
    ram_1r1w #(.AW(I_W+1), .DW(I_W)) u_next (.clk, .we(n_we), .waddr(n_waddr), .wdata(n_wdata), .re(e_re), .raddr(e_raddr), .rdata(n_rdata));
    ram_1r1w #(.AW(I_W+1), .DW(16)) u_gate (.clk, .we(g_we), .waddr(g_waddr), .wdata(g_wdata), .re(e_re), .raddr(e_raddr), .rdata(g_rdata));
endmodule
`default_nettype wire
