// Moves a stream of bytes from one alignment to another: byte p of the run comes in lane (a + p) mod 16 and leaves in lane (b + p) mod 16.
// Every beat but the first and the last is full on both sides.
`default_nettype none
module xs_align (
    input  wire          clk,
    input  wire          start,                 // takes a, b and len, forgets what was under way
    input  wire  [3:0]   a,
    input  wire  [3:0]   b,
    input  wire  [31:0]  len,                   // bytes, not 0
    input  wire          on,                    // 0 holds both sides
    input  wire          i_valid,
    output logic         i_ready,
    input  wire  [127:0] i_data,
    output logic         o_valid,
    input  wire          o_ready,
    output logic [127:0] o_data,
    output logic [15:0]  o_keep,
    output logic         o_last
);
    logic [28:0]  in_left, out_left;
    logic [127:0] prev;
    logic [3:0]   r, b_q, end_q;                // lane of byte 0 of the output in {next, previous}; first and last lane of the output
    logic         first, primed;
    logic [32:0]  in_n, out_n;
    logic [255:0] both;

    assign in_n    = {1'b0, len} + {29'd0, a} + 33'd15;
    assign out_n   = {1'b0, len} + {29'd0, b} + 33'd15;
    assign both    = {i_data, prev};
    assign o_data  = both[{1'b0, r, 3'd0} +: 128];
    assign o_valid = on && primed && out_left != '0 && (in_left == '0 || i_valid);
    assign o_last  = out_left == 29'd1;
    assign i_ready = on && in_left != '0 && (!primed || (o_valid && o_ready));
    always_comb begin
        o_keep = '1;
        if (first)  o_keep = o_keep & (16'hFFFF << b_q);
        if (o_last) o_keep = o_keep & (16'hFFFF >> (4'd15 - end_q));
    end

    always_ff @(posedge clk)
        if (start) begin
            in_left  <= in_n[32:4];
            out_left <= out_n[32:4];
            r        <= a - b;
            b_q      <= b;
            end_q    <= b + len[3:0] - 4'd1;
            first    <= 1'b1;
            primed   <= a < b;                  // then the first output beat needs one beat of input only
        end else begin
            if (i_valid && i_ready) begin
                in_left <= in_left - 29'd1;
                prev    <= i_data;
                primed  <= 1'b1;
            end
            if (o_valid && o_ready) begin
                out_left <= out_left - 29'd1;
                first    <= 1'b0;
            end
        end
endmodule
`default_nettype wire
