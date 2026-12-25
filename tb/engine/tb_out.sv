// eng_out, a store with latency and eng_reduce: from the sums of the down matrices to the sums over
// the experts of a token. Eight eng_fadd beside it take any pair of numbers.
`default_nettype none
module tb_out import eng_pkg::*; (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  signed [5:0]   cfg_exp_d,
    input  wire  [GD_W:0]       cfg_gd,
    input  wire  [7:0]          cfg_rest,       // chance in 256 that the store rests
    input  wire                 lt_valid,
    output logic                lt_ready,
    input  wire  [Q_W-1:0]      lt_q,
    input  wire  [ROW_W:0]      lt_tok,
    input  wire  [ID_W:0]       lt_row,
    input  wire                 i_valid,
    output logic                i_ready,
    input  wire  [Q_W-1:0]      i_q,
    input  wire  [GD_W-1:0]     i_grp,
    input  wire  [ROW_W-1:0]    i_row,
    input  wire  [1855:0]       i_data,
    output logic [NQ-1:0]       ev_down,
    output logic                ev_any,
    input  wire                 rd_valid,
    output logic                rd_ready,
    input  wire  [TOK_W-1:0]    rd_token,
    input  wire                 rd_last,
    input  wire  [15:0]         rd_gate,
    input  wire  [ID_W:0]       rd_row,
    output logic                o_valid,
    input  wire                 o_ready,
    output logic [TOK_W-1:0]    o_token,
    output logic [GD_W+1:0]     o_index,
    output logic                o_last,
    output logic [255:0]        o_data,
    input  wire                 f_valid,
    output logic                f_ready,
    input  wire  [255:0]        f_a, f_b,
    output logic                fy_valid,
    output logic [255:0]        f_y
);
    localparam int BUF_LG = 4, LAT = 9;
    logic pw_valid, pw_ready, pr_valid, pr_ready, pd_valid, b_re;
    logic [PS_W-1:0] pw_addr, pr_addr;
    logic [511:0] pw_data, pd_data, b_data;
    logic [BUF_LG-1:0] b_waddr, b_raddr;
    assign lt_ready = 1'b1;
    assign ev_any   = ev_down != '0;
    eng_out u_out (.clk, .rst_n, .cfg_exp_d, .cfg_gd, .lt_valid({1'b0, lt_valid}), .lt_q({3'd0, lt_q}), .lt_tok({6'd0, lt_tok}), .lt_row({14'd0, lt_row}),
        .i_valid, .i_ready, .i_q, .i_grp, .i_row, .i_data, .pw_valid, .pw_ready, .pw_addr, .pw_data, .ev_down);
    eng_reduce #(.BUF_LG(BUF_LG)) u_red (.clk, .rst_n, .cfg_gd, .rd_valid, .rd_ready, .rd('{token: rd_token, last: rd_last, gate: rd_gate, row: rd_row}),
        .pr_valid, .pr_ready, .pr_addr, .pd_valid, .b_waddr, .b_re, .b_raddr, .b_data, .o_valid, .o_ready, .o_token, .o_index, .o_last, .o_data);
    ram_1r1w #(.AW(BUF_LG), .DW(512)) u_buf (.clk, .we(pd_valid), .waddr(b_waddr), .wdata(pd_data), .re(b_re), .raddr(b_raddr), .rdata(b_data));

    logic [511:0]            mem [1 << PS_W];
    logic [LAT-1:0]          v;
    logic [LAT-1:0][511:0]   d;
    logic [31:0]             rnd;
    assign pd_valid = v[LAT-1];
    assign pd_data  = d[LAT-1];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            v <= '0;
            {pw_ready, pr_ready} <= '0;
            rnd <= 32'd1;
        end else begin
            rnd      <= rnd * 32'd69069 + 32'd1;
            pw_ready <= rnd[31:24] >= cfg_rest;
            pr_ready <= rnd[23:16] >= cfg_rest;
            v        <= {v[LAT-2:0], pr_valid && pr_ready};
        end
    always_ff @(posedge clk) begin
        if (pw_valid && pw_ready) mem[pw_addr] <= pw_data;
        d <= {d[LAT-2:0], pw_valid && pw_ready && pw_addr == pr_addr ? pw_data : mem[pr_addr]};
    end

    logic [3:1] fv;
    assign f_ready  = 1'b1;
    assign fy_valid = fv[3];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) fv <= '0;
        else        fv <= {fv[2:1], f_valid};
    for (genvar k = 0; k < 8; k++) begin : add
        eng_fadd u_add (.clk, .a(f_a[32*k +: 32]), .b(f_b[32*k +: 32]), .y(f_y[32*k +: 32]));
    end
endmodule
`default_nettype wire
