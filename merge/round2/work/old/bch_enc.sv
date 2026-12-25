// bch_enc: 512 data bits -> one stored word of 576 cells, one word per cycle.
//
// The code is fixed in bch_code_pkg. o_code = {3'b000 markers, parity cell,
// 60 check bits, data}. Every check bit and the parity cell are XOR trees over the
// data (about 256 inputs each), one cycle after an input register.
// Fixed latency ENC_LAT = 2, no back-pressure; o_valid follows i_valid.
`default_nettype none
module bch_enc
    import bch_code_pkg::*;
#(
    parameter int TAG_W = 8                     // travels with the word, unchanged
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 i_valid,
    input  wire  [TAG_W-1:0]    i_tag,
    input  wire  [K-1:0]        i_data,
    output logic                o_valid,
    output logic [TAG_W-1:0]    o_tag,
    output logic [CW-1:0]       o_code
);
    if (!CODE_OK) begin : g_bad_code
        $error("bch_code_pkg: generator polynomial is not of degree 60 with binary coefficients");
    end

    logic             v1;
    logic [TAG_W-1:0] tag1;
    logic [K-1:0]     d1;
    logic [R-1:0]     chk;
    logic             par;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            v1      <= 1'b0;
            o_valid <= 1'b0;
        end else begin
            v1      <= i_valid;
            o_valid <= v1;
        end

    // registers load only for valid words, so an idle encoder does not toggle
    always_ff @(posedge clk) begin
        if (i_valid) begin
            tag1 <= i_tag;
            d1   <= i_data;
        end
        if (v1) begin
            o_tag  <= tag1;
            o_code <= {NM'(0), par, chk, d1};
        end
    end

    for (genvar j = 0; j < R; j++) begin : g_chk
        assign chk[j] = ^(d1 & ENC_MASK[j]);
    end
    assign par = ^(d1 & PAR_MASK);
endmodule
`default_nettype wire
