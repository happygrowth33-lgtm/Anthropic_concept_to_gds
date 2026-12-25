// Stand-in for rtl/hbf_ecc/bch_dec.sv: the same ports and latency, decoded in software from the
// definition of the code (syndromes, Berlekamp-Massey with division, trial of every position).
// Lets the read path be tested without the real decoder, and serves as a second opinion on it.
`default_nettype none
module bch_dec #(
    parameter int TAG_W = 7,
    parameter int LAT   = 9
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 i_valid,
    input  wire  [TAG_W-1:0]    i_tag,
    input  wire  [575:0]        i_code,
    output logic                o_valid,
    output logic [TAG_W-1:0]    o_tag,
    output logic [511:0]        o_data,
    output logic [2:0]          o_ncorr,
    output logic                o_uecc,
    output logic                o_erased
);
    int alog [1023];
    int lg   [1024];
    int ev   [6][256];                          // value of a byte of coefficients at a^s, s = 1, 3 .. 11
    int up8  [6][1024];                         // times a^(8s)
    initial begin
        automatic int x = 1;
        for (int i = 0; i < 1023; i++) begin
            alog[i] = x;
            lg[x]   = i;
            x = x << 1;
            if (x > 1023) x = x ^ 'h409;
        end
        for (int i = 0; i < 6; i++) begin
            for (int b = 0; b < 256; b++) begin
                ev[i][b] = 0;
                for (int j = 0; j < 8; j++) if (((b >> j) & 1) != 0) ev[i][b] ^= alog[(j*(2*i+1)) % 1023];
            end
            up8[i][0] = 0;
            for (int b = 1; b < 1024; b++) up8[i][b] = alog[(lg[b] + 8*(2*i+1)) % 1023];
        end
    end
    function automatic int mul(input int a, input int b);
        return a == 0 || b == 0 ? 0 : alog[(lg[a] + lg[b]) % 1023];
    endfunction

    logic [511:0] d;
    int           n;
    bit           bad, er;
    task automatic decode(input logic [575:0] w);
        automatic logic [575:0] p = {4'd0, w[511:0], w[571:512]};       // bit i is the coefficient of x^i
        automatic bit           odd = ^w[572:0];
        automatic int           s [13];
        automatic int           c [14];
        automatic int           b [14];
        automatic int           t [14];
        automatic int           L = 0, m = 1, bb = 1, roots = 0, any = 0;
        automatic int           a [6];
        foreach (a[i]) a[i] = 0;
        for (int k = 71; k >= 0; k--)
            for (int i = 0; i < 6; i++) a[i] = up8[i][a[i]] ^ ev[i][p[8*k +: 8]];
        foreach (a[i]) any |= a[i];
        bad = 0;
        if (any != 0) begin
            foreach (s[i]) s[i] = 0;
            foreach (c[i]) c[i] = 0;
            foreach (b[i]) b[i] = 0;
            for (int i = 0; i < 6; i++)  s[2*i+1] = a[i];
            for (int i = 1; i <= 6; i++) s[2*i]   = mul(s[i], s[i]);
            c[0] = 1;
            b[0] = 1;
            for (int i = 0; i < 12; i++) begin
                automatic int dis = s[i+1];
                for (int j = 1; j <= L; j++) if (i + 1 - j > 0) dis ^= mul(c[j], s[i+1-j]);
                if (dis == 0) m++;
                else begin
                    automatic int q = alog[(lg[dis] + 1023 - lg[bb]) % 1023];
                    t = c;
                    for (int j = 0; j + m < 14; j++) c[j+m] ^= mul(q, b[j]);
                    if (2*L <= i) begin
                        L  = i + 1 - L;
                        b  = t;
                        bb = dis;
                        m  = 1;
                    end else m++;
                end
            end
            if (L <= 6)
                for (int j = 0; j < 572; j++) begin
                    automatic int v = 0;
                    for (int i = 0; i <= L; i++) if (c[i] != 0) v ^= alog[(lg[c[i]] + i*(1023 - j)) % 1023];
                    if (v == 0) begin
                        roots++;
                        p[j] ^= 1'b1;
                    end
                end
            bad = L > 6 || roots != L;
        end
        // the parity cell is a cell like the others: six wrong ones including it are corrected
        odd ^= roots[0];
        n    = roots + 32'(odd);
        er   = $countones(w[575:573]) >= 2 && $countones(~w[571:0]) <= 8;
        bad  = (bad || n > 6) && !er;
        if (bad || er) n = 0;
        d    = p[571:60];
    endtask

    logic [LAT-1:0]                      v;
    logic [LAT-1:0][TAG_W+512+3+2-1:0]   q;
    assign o_valid = v[LAT-1];
    assign {o_tag, o_data, o_ncorr, o_uecc, o_erased} = q[LAT-1];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) v <= '0;
        else        v <= {v[LAT-2:0], i_valid};
    always_ff @(posedge clk) begin
        if (i_valid) decode(i_code);
        q <= {q[LAT-2:0], {i_tag, d, 3'(n), bad, er}};      // no loop: the simulator got it wrong
    end
endmodule
`default_nettype wire
