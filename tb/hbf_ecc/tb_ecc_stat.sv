// tb_ecc_stat: long random runs, checked inside the simulator because they are too many
// words for Python. Random data -> bch_enc -> wrong cells -> bch_dec -> bch_enc again:
//   - a word given out as corrected must lie exactly o_ncorr cells from what was read,
//     so the second encoder checks every answer, right or wrong;
//   - with at most 6 wrong cells the data must come back, with 7 the word must be uecc.
//   mode 0: exactly w wrong cells among c[572:0] and mw among the three marker cells
//   mode 1: each of the 576 cells is wrong with probability p32 / 2^32
// The settings are ports, so one build serves every run; they are read at reset.
// Words are counted by the number of wrong cells in c[572:0] (hist_*), up to NH-1.
`default_nettype none
module tb_ecc_stat
    import bch_code_pkg::*;
(
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 mode,
    input  wire  [9:0]          w,
    input  wire  [1:0]          mw,
    input  wire  [31:0]         p32,
    input  wire  [63:0]         seed,
    input  wire                 run,            // a new word every cycle while high
    output logic [63:0]         n_words,
    output logic [63:0]         n_ok,           // data right (clean or corrected)
    output logic [63:0]         n_uecc,
    output logic [63:0]         n_mis,          // given out as corrected, data wrong
    output logic [63:0]         n_erased,
    output logic [63:0]         n_bad           // an answer the code does not allow
);
    localparam int NH = 32;
    localparam int TW = 8;
    logic [NH-1:0][31:0] hist_n, hist_uecc, hist_mis;

    logic [63:0] rs;                            // splitmix64 state
    function automatic logic [63:0] mix(logic [63:0] s);
        logic [63:0] z;
        z = s;
        z = (z ^ (z >> 30)) * 64'hbf58476d1ce4e5b9;
        z = (z ^ (z >> 27)) * 64'h94d049bb133111eb;
        return z ^ (z >> 31);
    endfunction

    // ---------------------------------------------------- words and errors
    logic             e_v, d_v, r_v;
    logic [TW-1:0]    e_tag, slot;
    logic [K-1:0]     e_data;
    logic [CW-1:0]    d_code;
    logic [TW-1:0]    d_tag;
    logic             eo_v, do_v, ro_v;
    logic [TW-1:0]    eo_tag, do_tag, ro_tag;
    logic [CW-1:0]    eo_code, ro_code;
    logic [K-1:0]     do_data;
    logic [2:0]       do_ncorr;
    logic             do_uecc, do_erased;

    logic [K-1:0]     d_mem   [1 << TW];
    logic [CW-1:0]    r_mem   [1 << TW];
    int               w_mem   [1 << TW];
    logic [K-1:0]     o_data  [1 << TW];
    logic [2:0]       o_ncorr [1 << TW];
    logic             o_uecc  [1 << TW];
    logic             o_er    [1 << TW];

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            // a scrambled start: with seed * step, nearby seeds gave the same error patterns a few
            // words apart (the redraw of a repeated cell brings the shifted streams back in step)
            rs   <= mix(seed + 64'h9e3779b97f4a7c15);
            slot <= '0;
            e_v  <= 1'b0;
        end else begin
            logic [63:0] s;
            s = rs;
            e_v <= run;
            if (run) begin
                for (int i = 0; i < K / 64; i++) begin
                    s = s + 64'h9e3779b97f4a7c15;
                    e_data[64*i +: 64] <= mix(s);
                end
                e_tag <= slot;
                slot  <= slot + 1'b1;
            end
            // wrong cells, chosen when the encoder gives the word out
            d_v <= eo_v;
            if (eo_v) begin
                logic [CW-1:0] e;
                int p;
                e = '0;
                if (!mode) begin
                    for (int n = 0; n < int'(w); n++) begin
                        do begin
                            s = s + 64'h9e3779b97f4a7c15;
                            p = int'(mix(s) % 64'(N + 1));
                        end while (e[p]);
                        e[p] = 1'b1;
                    end
                    for (int n = 0; n < int'(mw); n++) begin
                        do begin
                            s = s + 64'h9e3779b97f4a7c15;
                            p = N + 1 + int'(mix(s) % 64'd3);
                        end while (e[p]);
                        e[p] = 1'b1;
                    end
                end else begin
                    for (int i = 0; i < CW / 2; i++) begin
                        logic [63:0] z;
                        s = s + 64'h9e3779b97f4a7c15;
                        z = mix(s);
                        e[2*i]   = z[31:0] < p32;
                        e[2*i+1] = z[63:32] < p32;
                    end
                end
                d_code         <= eo_code ^ e;
                d_tag          <= eo_tag;
                r_mem[eo_tag]  <= eo_code ^ e;
                w_mem[eo_tag]  <= $countones(e[N:0]);
            end
            rs <= s;
        end

    always_ff @(posedge clk)
        if (e_v) d_mem[e_tag] <= e_data;

    bch_enc #(.TAG_W(TW)) u_enc (
        .clk, .rst_n, .i_valid(e_v), .i_tag(e_tag), .i_data(e_data),
        .o_valid(eo_v), .o_tag(eo_tag), .o_code(eo_code));

    bch_dec #(.TAG_W(TW)) u_dec (
        .clk, .rst_n, .i_valid(d_v), .i_tag(d_tag), .i_code(d_code),
        .o_valid(do_v), .o_tag(do_tag), .o_data(do_data), .o_ncorr(do_ncorr),
        .o_uecc(do_uecc), .o_erased(do_erased));

    // the decoded data, encoded again
    bch_enc #(.TAG_W(TW)) u_chk (
        .clk, .rst_n, .i_valid(do_v), .i_tag(do_tag), .i_data(do_data),
        .o_valid(ro_v), .o_tag(ro_tag), .o_code(ro_code));
    assign r_v = ro_v;

    always_ff @(posedge clk)
        if (do_v) begin
            o_data[do_tag]  <= do_data;
            o_ncorr[do_tag] <= do_ncorr;
            o_uecc[do_tag]  <= do_uecc;
            o_er[do_tag]    <= do_erased;
        end

    // ---------------------------------------------------------- checks
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            n_words   <= '0;
            n_ok      <= '0;
            n_uecc    <= '0;
            n_mis     <= '0;
            n_erased  <= '0;
            n_bad     <= '0;
            hist_n    <= '0;
            hist_uecc <= '0;
            hist_mis  <= '0;
        end else if (r_v) begin
            int  nw, h, away;
            logic bad;
            nw   = w_mem[ro_tag];
            h    = nw < NH ? nw : NH - 1;
            away = $countones((ro_code ^ r_mem[ro_tag]) & {{(CW-N-1){1'b0}}, {(N+1){1'b1}}});
            bad  = 1'b0;
            n_words   <= n_words + 1;
            hist_n[h] <= hist_n[h] + 1;
            if (o_er[ro_tag]) begin
                n_erased <= n_erased + 1;
                bad = 1'b1;                     // random data has far more than 8 zeros
            end else if (o_uecc[ro_tag]) begin
                n_uecc       <= n_uecc + 1;
                hist_uecc[h] <= hist_uecc[h] + 1;
                bad = nw <= T;
            end else begin
                if (o_data[ro_tag] == d_mem[ro_tag]) begin
                    n_ok <= n_ok + 1;
                    bad = nw > T || int'(o_ncorr[ro_tag]) != nw;
                end else begin
                    n_mis       <= n_mis + 1;
                    hist_mis[h] <= hist_mis[h] + 1;
                    bad = nw <= T + 1;
                end
                if (away != int'(o_ncorr[ro_tag]) || int'(o_ncorr[ro_tag]) > T) bad = 1'b1;
            end
            if (bad) begin
                n_bad <= n_bad + 1;
                if (n_bad < 10)
                    $display("tb_ecc_stat: bad answer, %0d wrong cells, ncorr %0d, uecc %0d, erased %0d, distance %0d",
                             nw, o_ncorr[ro_tag], o_uecc[ro_tag], o_er[ro_tag], away);
            end
        end
endmodule
`default_nettype wire
