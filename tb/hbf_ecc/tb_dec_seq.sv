// The folded decoder against bch_dec: the same words into both, all outputs equal. Words with 0 .. 9 wrong cells (every weight
// equally often), with wrong marker cells, erased words with 0 .. 11 zeros, and random cells.
//   PATH=eda/bin: --binary --timing --assert -j 1 --top-module tb_dec_seq <bch_code_pkg bch_enc bch_dec bch_dec_seq tb_dec_seq>
`default_nettype none
module tb_dec_seq;
    import bch_code_pkg::*;
    parameter int WORDS = 200000, P = 16;
    logic clk = 0, rst_n = 0, e_v = 0, e_o, v = 0, a_v, b_v, a_u, b_u, a_e, b_e;
    logic [K-1:0] e_d, a_d, b_d;
    logic [CW-1:0] e_c, c;
    logic [2:0] a_n, b_n;
    logic [7:0] a_t, b_t, tag = 0;
    always #500 clk = !clk;
    bch_enc #(.TAG_W(1)) u_enc (.clk, .rst_n, .i_valid(e_v), .i_tag(1'b0), .i_data(e_d), .o_valid(e_o), .o_tag(), .o_code(e_c));
    bch_dec #(.TAG_W(8)) u_ref (.clk, .rst_n, .i_valid(v), .i_tag(tag), .i_code(c), .o_valid(a_v), .o_tag(a_t), .o_data(a_d), .o_ncorr(a_n), .o_uecc(a_u), .o_erased(a_e));
    bch_dec_seq #(.TAG_W(8), .P(P)) u_seq (.clk, .rst_n, .i_valid(v), .i_tag(tag), .i_code(c), .o_valid(b_v), .o_tag(b_t), .o_data(b_d), .o_ncorr(b_n), .o_uecc(b_u), .o_erased(b_e));
    int seen [4] = '{default: 0}, per_n [8] = '{default: 0}, lat = 0, t0 = 0, now = 0, bad = 0;
    logic [K-1:0] r_d; logic [2:0] r_n; logic r_u, r_e; logic [7:0] r_t;
    always @(posedge clk) begin
        now <= now + 1;
        if (a_v) begin r_d <= a_d; r_n <= a_n; r_u <= a_u; r_e <= a_e; r_t <= a_t; end
    end
    initial begin
        repeat (5) @(posedge clk);
        rst_n <= 1;
        for (int i = 0; i < WORDS; i++) begin
            int kind, w;
            kind = i % 16;
            for (int k = 0; k < K; k += 32) e_d[k +: 32] <= $urandom();
            e_v <= 1; @(posedge clk); e_v <= 0;
            while (!e_o) @(negedge clk);
            c = e_c;
            w = (i / 16) % 12;
            if (kind == 13) c = '1;                             // erased, with a few cells that read 0
            if (kind == 14) for (int k = 0; k < CW; k += 32) c[k +: 32] = $urandom();
            if (kind < 14) for (int k = 0; k < w && (kind == 13 || k < 9); k++) c[$urandom_range(kind == 12 ? CW-1 : N)] ^= 1'b1;
            if (kind == 15) c[MK +: NM] ^= NM'($urandom());
            @(posedge clk); v <= 1; tag <= tag + 1'b1; t0 = now;
            @(posedge clk); v <= 0; c <= 'x;
            do @(negedge clk); while (!b_v);
            lat = now - t0;
            if (r_d !== b_d || r_n !== b_n || r_u !== b_u || r_e !== b_e || r_t !== b_t) begin
                bad++;
                if (bad < 6) $display("word %0d kind %0d w %0d: n %0d %0d uecc %b %b erased %b %b data equal %b tag %0d %0d", i, kind, w, r_n, b_n, r_u, b_u, r_e, b_e, r_d == b_d, r_t, b_t);
            end
            seen[{r_u, r_e}]++; per_n[r_n]++;
        end
        $display("%0d words, %0d different; good %0d, erased %0d, uncorrectable %0d; corrected 0..6: %p; %0d cycles per word", WORDS, bad, seen[0], seen[1], seen[2], per_n, lat);
        if (bad != 0) $fatal(1);
        $finish;
    end
endmodule
`default_nettype wire
