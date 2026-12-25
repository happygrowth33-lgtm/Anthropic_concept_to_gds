// tb_root: proof that bch_root (the root search of bch_dec) reports exactly the roots of Lambda.
//
// Every coordinate x[k][j] inside bch_root is an XOR of bits of lam, a linear function of the 70 bits
// of Lambda. A linear function is fixed by its values at the 70 unit vectors, and lam = 0 shows
// that there is no constant: if x[k] equals c(Lambda(a^-k)) for these 71 patterns, it does for
// every Lambda. c = (c_0 .. c_9), c_j(y) = Tr(a^-15j y), is computed here from the arithmetic of
// bch_code_pkg (gf_mul, gf_sq, ALPHA), not from the script that wrote bch_root; c is one-to-one
// (checked below), so x[k] = 0 exactly when Lambda(a^-k) = 0. After that, random Lambda with
// chosen roots and random Lambda without check root itself, and sums check that x is linear.
`default_nettype none
module tb_root;
    import bch_code_pkg::*;

    gf_t [T:0]              lam;
    logic [N-1:0][M-1:0]    x;
    logic [N-1:0]           root;

    bch_root dut (.lam, .root);
    // the values inside the slices; slices hold the positions in the order of the pins: 60..571, then 0..59
    localparam int NP = N / 4;
    for (genvar i = 0; i < N; i++) begin : g_x
        localparam int POS = i < K ? i + R : i - K;
        if      (i / NP == 0) assign x[POS] = dut.u_s0.x[i % NP];
        else if (i / NP == 1) assign x[POS] = dut.u_s1.x[i % NP];
        else if (i / NP == 2) assign x[POS] = dut.u_s2.x[i % NP];
        else                  assign x[POS] = dut.u_s3.x[i % NP];
    end

    function automatic gf_t tr(gf_t y);         // Tr(y), 0 or 1
        gf_t t, s;
        t = y;
        s = y;
        for (int i = 1; i < M; i++) begin
            s = gf_sq(s);
            t ^= s;
        end
        if (t[M-1:1] != '0) $fatal(1, "trace is not 0 or 1");
        return t;
    endfunction

    function automatic gf_t at(gf_t [T:0] l, int k);   // Lambda(a^-k)
        int e;
        gf_t y;
        e = (Q - k) % Q;
        y = '0;
        for (int i = 0; i <= T; i++) y ^= gf_mul(l[i], ALPHA[(i * e) % Q]);
        return y;
    endfunction

    function automatic gf_t coord(gf_t y);      // bit j: c_j(y)
        gf_t c, t;
        for (int j = 0; j < M; j++) begin
            t = tr(gf_mul(ALPHA[(Q - 15 * j) % Q], y));
            c[j] = t[0];
        end
        return c;
    endfunction

    logic [N-1:0][M-1:0] xa, xb;
    gf_t [T:0]           la, lb;
    int unsigned         seed;
    int                  bad_unit, bad_rand, bad_root, bad_lin, roots_seen, words;

    task automatic settle();
        #1;
    endtask

    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        void'($urandom(seed));
        bad_unit = 0; bad_rand = 0; bad_root = 0; bad_lin = 0; roots_seen = 0; words = 0;

        // c is one-to-one: the images of the ten unit vectors are independent
        begin
            gf_t rows [M];
            int  r;
            for (int b = 0; b < M; b++) rows[b] = coord(gf_t'(1) << b);
            r = 0;
            for (int bit_ = 0; bit_ < M; bit_++) begin
                int piv;
                piv = -1;
                for (int i = r; i < M; i++) if (rows[i][bit_] && piv < 0) piv = i;
                if (piv >= 0) begin
                    gf_t tmp;
                    tmp = rows[piv]; rows[piv] = rows[r]; rows[r] = tmp;
                    for (int i = 0; i < M; i++) if (i != r && rows[i][bit_]) rows[i] ^= rows[r];
                    r++;
                end
            end
            if (r != M) $fatal(1, "the coordinates c_j are not independent (rank %0d)", r);
        end

        // the 71 patterns: none and each bit of Lambda alone
        for (int p = 0; p <= (T + 1) * M; p++) begin
            lam = '0;
            if (p > 0) lam[(p - 1) / M][(p - 1) % M] = 1'b1;
            settle();
            for (int k = 0; k < N; k++)
                if (x[k] !== coord(at(lam, k))) begin
                    if (bad_unit < 10) $display("WRONG pattern %0d position %0d: x %h, wanted %h", p, k, x[k], coord(at(lam, k)));
                    bad_unit++;
                end
        end

        // sums: x(a + b) = x(a) + x(b)
        for (int n = 0; n < 200; n++) begin
            for (int i = 0; i <= T; i++) begin la[i] = gf_t'($urandom); lb[i] = gf_t'($urandom); end
            lam = la; settle(); xa = x;
            lam = lb; settle(); xb = x;
            lam = la ^ lb; settle();
            if (x !== (xa ^ xb)) bad_lin++;
        end

        // random Lambda with 0..6 chosen roots among all 1023 exponents, times a random constant
        for (int n = 0; n < 3000; n++) begin
            gf_t [T:0]  l;
            int         ks [T];
            int         nr;
            gf_t        c, xr;
            logic [N-1:0] want;
            nr = $urandom % (T + 1);
            l = '0;
            l[0] = gf_t'(1);
            want = '0;
            for (int i = 0; i < nr; i++) begin
                bit again;
                do begin
                    ks[i] = (n % 4 == 0) ? $urandom % Q : $urandom % N;   // mostly inside the word
                    again = 0;
                    for (int j = 0; j < i; j++) if (ks[j] == ks[i]) again = 1;
                end while (again);
                xr = ALPHA[ks[i]];                      // factor 1 + a^k x: root at x = a^-k
                for (int d = T; d >= 1; d--) l[d] ^= gf_mul(xr, l[d-1]);
                if (ks[i] < N) want[ks[i]] = 1'b1;
            end
            do c = gf_t'($urandom); while (c == '0);
            for (int d = 0; d <= T; d++) l[d] = gf_mul(c, l[d]);
            lam = l;
            settle();
            words++;
            roots_seen += $countones(root);
            if (root !== want) begin
                if (bad_root < 10) $display("WRONG roots for %0d chosen roots: got %0d", nr, $countones(root));
                bad_root++;
            end
            for (int k = 0; k < N; k++) if (x[k] !== coord(at(lam, k))) bad_rand++;
        end

        // random Lambda, nothing chosen
        for (int n = 0; n < 2000; n++) begin
            logic [N-1:0] want;
            for (int i = 0; i <= T; i++) lam[i] = gf_t'($urandom);
            settle();
            words++;
            for (int k = 0; k < N; k++) want[k] = at(lam, k) == '0;
            roots_seen += $countones(root);
            if (root !== want) bad_root++;
        end

        $display("tb_root: 71 patterns %0s (%0d wrong values), linear %0s (%0d), %0d random Lambda: %0d roots, %0d wrong root vectors, %0d wrong values",
                 bad_unit == 0 ? "equal" : "DIFFER", bad_unit, bad_lin == 0 ? "yes" : "NO", bad_lin, words, roots_seen, bad_root, bad_rand);
        if (bad_unit == 0 && bad_lin == 0 && bad_root == 0 && bad_rand == 0) $display("tb_root: PASS");
        else $display("tb_root: FAIL");
        $finish;
    end
endmodule
`default_nettype wire
