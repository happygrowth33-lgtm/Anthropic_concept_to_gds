// tb_ecc_ind: bch_enc and the decoder with their ports and nothing around them, for the C++
// bench ind_bench.cpp, and two functions of bch_code_pkg that it tries for every argument.
// The decoder is hbf_ecc_dec, the block of the layout, so flow/gate_test.py can put its finished
// netlist here; HOLD=0 has bch_dec alone, which the block does not offer.
`default_nettype none
module tb_ecc_ind
    import bch_code_pkg::*;
#(
    parameter int TAG_W = 8,
    parameter int HOLD  = 1
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 e_valid,
    input  wire  [TAG_W-1:0]    e_tag,
    input  wire  [511:0]        e_data,
    output logic                eo_valid,
    output logic [TAG_W-1:0]    eo_tag,
    output logic [575:0]        eo_code,
    input  wire                 d_valid,
    input  wire  [TAG_W-1:0]    d_tag,
    input  wire  [575:0]        d_code,
    output logic                do_valid,
    output logic [TAG_W-1:0]    do_tag,
    output logic [511:0]        do_data,
    output logic [2:0]          do_ncorr,
    output logic                do_uecc,
    output logic                do_erased,
    input  wire  [9:0]          f_a,
    input  wire  [9:0]          f_b,
    output logic [9:0]          f_mul,
    output logic [9:0]          f_sq,
    output logic [7:0]          enc_lat,        // the latencies that bch_code_pkg tells its users
    output logic [7:0]          dec_lat
);
    assign enc_lat = 8'(ENC_LAT);
    assign dec_lat = 8'(DEC_LAT);
    bch_enc #(.TAG_W(TAG_W)) u_enc (
        .clk, .rst_n, .i_valid(e_valid), .i_tag(e_tag), .i_data(e_data),
        .o_valid(eo_valid), .o_tag(eo_tag), .o_code(eo_code));

    if (HOLD != 0) begin : g_dec
        hbf_ecc_dec #(.TAG_W(TAG_W)) u_dec (
            .clk, .rst_n, .v(d_valid), .tag(d_tag), .code(d_code),
            .o_v(do_valid), .o_tag(do_tag), .o_data(do_data), .o_ncorr(do_ncorr),
            .o_uecc(do_uecc), .o_erased(do_erased));
    end else begin : g_dec
        bch_dec #(.TAG_W(TAG_W), .HOLD(1'b0)) u_dec (
            .clk, .rst_n, .i_valid(d_valid), .i_tag(d_tag), .i_code(d_code),
            .o_valid(do_valid), .o_tag(do_tag), .o_data(do_data), .o_ncorr(do_ncorr),
            .o_uecc(do_uecc), .o_erased(do_erased));
    end

    assign f_mul = gf_mul(f_a, f_b);
    assign f_sq  = gf_sq(f_a);
endmodule
`default_nettype wire
