// dma_ecc: stands in for rtl/hbf_ecc/bch_dec.sv when the real channel of the base die is joined: translated, the real decoder is half of the whole program
// (25 of 54 MB) and nobody can wait for it. Same ports, same nine cycles. The model of the core dies gives, at cfg_rber = 0, only words without a wrong cell or
// with exactly seven, and seven the real decoder always reports as lost; so every word with a wrong cell is one here. (run.py with REAL_ECC=1 takes the real one.)
`default_nettype none
module bch_dec
    import bch_code_pkg::*;
#(
    parameter int TAG_W = 8,
    parameter bit HOLD  = 1'b1
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 i_valid,
    input  wire  [TAG_W-1:0]    i_tag,
    input  wire  [CW-1:0]       i_code,
    output logic                o_valid,
    output logic [TAG_W-1:0]    o_tag,
    output logic [K-1:0]        o_data,
    output logic [2:0]          o_ncorr,
    output logic                o_uecc,
    output logic                o_erased
);
    localparam int L = DEC_LAT - 1;
    logic [L:1]            v, u, e;
    logic [L:1][TAG_W-1:0] tag;
    logic [L:1][K-1:0]     d;
    logic [R-1:0]          diff;                // check bits that do not fit
    logic                  blank;
    always_comb begin
        for (int j = 0; j < R; j++) diff[j] = ^(i_code[K-1:0] & ENC_MASK[j]) ^ i_code[K+j];
        blank = $countones(i_code[CW-1:MK]) >= 2 && $countones(~i_code[N-1:0]) <= ZMAX;
    end
    assign o_ncorr = '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {v, o_valid, o_uecc, o_erased} <= '0;
        else begin
            v        <= {v[L-1:1], i_valid};
            o_valid  <= v[L];
            o_uecc   <= v[L] && u[L] && !e[L];
            o_erased <= v[L] && e[L];
        end
    always_ff @(posedge clk) begin
        if (i_valid || HOLD == 1'b0) begin
            tag[1] <= i_tag;
            d[1]   <= i_code[K-1:0];
            u[1]   <= diff != '0 || ^i_code[N:0];
            e[1]   <= blank;
        end
        for (int k = 2; k <= L; k++) if (v[k-1]) begin
            tag[k] <= tag[k-1];
            d[k]   <= d[k-1];
            u[k]   <= u[k-1];
            e[k]   <= e[k-1];
        end
        if (v[L]) begin
            o_tag  <= tag[L];
            o_data <= d[L];
        end
    end
endmodule
`default_nettype wire
