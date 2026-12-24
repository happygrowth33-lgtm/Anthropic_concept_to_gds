// RTL and gate-level pe_row side by side on the same random stimulus.
`default_nettype none
module tb_pe_gates (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         int4,
    input  wire  [6:0]  tok,
    input  wire  [7:0]  gap_pm,             // chance of an idle cycle, out of 256
    input  wire         corners,            // only the largest magnitudes
    output logic [31:0] blocks, results, diffs
);
    logic         v, first, last, m;
    logic [6:0]   k;
    logic [511:0] w;
    logic [127:0] x;
    logic [5:0]   n;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            v <= 1'b0;
            n <= '0;
        end else begin
            v <= $urandom_range(255) >= 32'(gap_pm);
            if (v) n <= n + 1'b1;
        end
    assign first = n == '0;
    assign last  = &n;
    always_ff @(posedge clk) begin
        m <= int4;
        k <= tok;
        for (int i = 0; i < 16; i++) w[i*32 +: 32] <= $urandom;
        for (int i = 0; i < 4;  i++) x[i*32 +: 32] <= $urandom;
        if (corners) begin
            for (int i = 0; i < 64; i++) w[i*8 +: 8] <= $urandom_range(1) != 0 ? 8'h80 : 8'h7f;
            for (int i = 0; i < 16; i++) x[i*8 +: 8] <= $urandom_range(1) != 0 ? 8'h80 : 8'h7f;
        end
    end

    logic [1:0]              vo, fo, lo, mo, yv;
    logic [1:0][6:0]         ko;
    logic [1:0][511:0]       wo;
    logic [1:0][3:0][27:0]   yh, yl;
    pe_row u_rtl (.clk, .rst_n, .v_i(v), .first_i(first), .last_i(last), .int4_i(m), .tok_i(k), .w_i(w), .x_i(x),
        .v_o(vo[0]), .first_o(fo[0]), .last_o(lo[0]), .int4_o(mo[0]), .tok_o(ko[0]), .w_o(wo[0]),
        .y_v(yv[0]), .y_hi(yh[0]), .y_lo(yl[0]));
    pe_row_gates u_gate (.clk, .rst_n, .v_i(v), .first_i(first), .last_i(last), .int4_i(m), .tok_i(k), .w_i(w), .x_i(x),
        .v_o(vo[1]), .first_o(fo[1]), .last_o(lo[1]), .int4_o(mo[1]), .tok_o(ko[1]), .w_o(wo[1]),
        .y_v(yv[1]), .y_hi(yh[1]), .y_lo(yl[1]));

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            blocks  <= '0;
            results <= '0;
            diffs   <= '0;
        end else begin
            blocks  <= blocks + 32'(v);
            results <= results + 32'(yv[0]);
            if (vo[0] != vo[1] || yv[0] != yv[1]
                || (vo[0] && {fo[0], lo[0], mo[0], ko[0], wo[0]} != {fo[1], lo[1], mo[1], ko[1], wo[1]})
                || (yv[0] && {yh[0], yl[0]} != {yh[1], yl[1]})) diffs <= diffs + 1'b1;
        end
endmodule
`default_nettype wire
