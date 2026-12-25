// tb_ecc: bch_enc and bch_dec side by side, each with its own ports, driven by cocotb
// (test_ecc.py). Also counts how many register bits of the decoder change, by group, to
// measure what holding the late stages on clean words saves and to estimate power.
`default_nettype none
module tb_ecc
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
    input  wire                 tog_clr,
    // bits that changed, summed over the cycles since tog_clr, per group of decoder registers
    output logic [63:0]         tog_c1,         // input register
    output logic [63:0]         tog_pipe,       // data, tag and flags on their way
    output logic [63:0]         tog_zero,       // zero count of erased words
    output logic [63:0]         tog_late,       // registers of stages 3-8 (syndromes to root counts)
    output logic [63:0]         tog_out,        // output registers
    output logic [63:0]         tog_net,        // nets: BM outputs and root flags
    output logic [63:0]         n_cyc,          // cycles counted
    output logic [5:0][15:0]    grp_bits        // bits in each group, tog_c1 first
);
    bch_enc #(.TAG_W(TAG_W)) u_enc (
        .clk, .rst_n, .i_valid(e_valid), .i_tag(e_tag), .i_data(e_data),
        .o_valid(eo_valid), .o_tag(eo_tag), .o_code(eo_code));

    bch_dec #(.TAG_W(TAG_W), .HOLD(HOLD != 0)) u_dec (
        .clk, .rst_n, .i_valid(d_valid), .i_tag(d_tag), .i_code(d_code),
        .o_valid(do_valid), .o_tag(do_tag), .o_data(do_data), .o_ncorr(do_ncorr),
        .o_uecc(do_uecc), .o_erased(do_erased));

    // ------------------------------------------------------------- toggles
    localparam int NGR = 6;
    logic [NGR-1:0][63:0] tog;
    function automatic logic [63:0] bits_changed(logic [CW*12-1:0] a, logic [CW*12-1:0] b);
        return 64'($countones(a ^ b));
    endfunction
    logic [NGR-1:0][CW*12-1:0] grp, grp_q;      // each group padded to one width
    assign grp[0] = (CW*12)'(u_dec.c1);
    assign grp[1] = (CW*12)'({u_dec.data, u_dec.tag, u_dec.sp, u_dec.mk, u_dec.er});
    assign grp[2] = (CW*12)'({u_dec.z2, u_dec.z3, u_dec.z4});
    // B and gamma after the last BM step feed nothing, so synthesis drops them: not counted
    assign grp[3] = (CW*12)'({u_dec.syn, u_dec.st[6:3], u_dec.st[7].lam, u_dec.st[7].len, u_dec.rt, u_dec.pc, u_dec.len});
    assign grp[4] = (CW*12)'({u_dec.o_data, u_dec.o_tag, u_dec.o_ncorr, u_dec.o_uecc, u_dec.o_erased, u_dec.o_valid});
    assign grp[5] = (CW*12)'({u_dec.st_d, u_dec.root});
    always_ff @(posedge clk) begin
        grp_q <= grp;
        for (int g = 0; g < NGR; g++) tog[g] <= tog_clr ? '0 : tog[g] + bits_changed(grp[g], grp_q[g]);
        n_cyc <= tog_clr ? '0 : n_cyc + 1;
    end
    assign {tog_net, tog_out, tog_late, tog_zero, tog_pipe, tog_c1} = tog;
    assign grp_bits = {16'($bits({u_dec.st_d, u_dec.root})),
                       16'($bits({u_dec.o_data, u_dec.o_tag, u_dec.o_ncorr, u_dec.o_uecc, u_dec.o_erased, u_dec.o_valid})),
                       16'($bits({u_dec.syn, u_dec.st[6:3], u_dec.st[7].lam, u_dec.st[7].len, u_dec.rt, u_dec.pc, u_dec.len})),
                       16'($bits({u_dec.z2, u_dec.z3, u_dec.z4})),
                       16'($bits({u_dec.data, u_dec.tag, u_dec.sp, u_dec.mk, u_dec.er})),
                       16'($bits(u_dec.c1))};

    // ---------------------------------------------------------- assertions
    /* verilator lint_off SYNCASYNCNET */
    logic [ENC_LAT:0] ev;
    logic [DEC_LAT:0] dv;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ev <= '0;
            dv <= '0;
        end else begin
            ev <= {ev[ENC_LAT-1:0], e_valid};
            dv <= {dv[DEC_LAT-1:0], d_valid};
        end
    // fixed latency, valid never invented or lost; programmed words carry 000 markers
    a_enc_lat: assert property (@(posedge clk) disable iff (!rst_n) eo_valid == ev[ENC_LAT-1]);
    a_dec_lat: assert property (@(posedge clk) disable iff (!rst_n) do_valid == dv[DEC_LAT-1]);
    a_marks:   assert property (@(posedge clk) disable iff (!rst_n) eo_valid |-> eo_code[575:573] == 3'b000);
    a_even:    assert property (@(posedge clk) disable iff (!rst_n) eo_valid |-> ^eo_code[572:0] == 1'b0);
    /* verilator lint_on SYNCASYNCNET */
endmodule
`default_nettype wire
