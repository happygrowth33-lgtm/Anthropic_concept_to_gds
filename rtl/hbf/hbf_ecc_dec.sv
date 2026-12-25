// hbf_ecc_dec: one decoder of the base die as the read path sees it. Takes a word of 576
// cells per cycle; the result comes a fixed number of cycles later, together with the tag.
`default_nettype none
module hbf_ecc_dec
    import hbf_pkg::*;
#(
    parameter int TAG_W = 7
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 v,
    input  wire  [TAG_W-1:0]    tag,
    input  wire  [CW_W-1:0]     code,
    output logic                o_v,
    output logic [TAG_W-1:0]    o_tag,
    output logic [511:0]        o_data,
    output logic [2:0]          o_ncorr,
    output logic                o_uecc,
    output logic                o_erased
);
    bch_dec #(.TAG_W(TAG_W)) u_dec (
        .clk, .rst_n, .i_valid(v), .i_tag(tag), .i_code(code),
        .o_valid(o_v), .o_tag, .o_data, .o_ncorr, .o_uecc, .o_erased);
endmodule
`default_nettype wire
