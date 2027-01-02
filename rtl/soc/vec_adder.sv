// vec_adder: r' = r + addends for a line of numbers, in the RAM of a cluster. Reads BF16, adds in FP32 in the order of the addends, rounds to BF16 at the end:
// the arithmetic of the expert engine (eng_fadd), so the same bits as soc.md section 10 asks for. In software one sum costs the core about 45 cycles.
//
//   word 0  {lines less one 16+9, place of r 0+11}            places in units of 64 bytes, multiples of 4; a line has 128 numbers
//   word 1  {step from addend to addend 16+11, place of addend 0 0+11}
//   word 2  bit i: addend i counts; its write starts          no bit: r is only cleaned (exponent 0 becomes +0)
//
// One line after the other: r into the sums, then every addend in eight beats of 16 numbers, then the result back to the place of r.
`default_nettype none
module vec_adder
    import vec_pkg::*;
#(
    parameter int BEAT_LG = 3                           // 128 >> BEAT_LG adders
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 c_valid,
    output logic                c_ready,
    input  wire  [95:0]         c_d,
    output logic                open,
    output logic                e_sum,                  // a place outside of the RAM: the rest is not done
    // RAM: data one cycle after a grant
    output logic                r_req,
    input  wire                 r_gnt,
    output logic [RAM_LG-1:0]   r_addr,
    input  wire  [2047:0]       r_data,
    output logic                w_req,
    input  wire                 w_gnt,
    output logic [RAM_LG-1:0]   w_addr,
    output logic [2047:0]       w_data
);
    localparam int B = 1 << BEAT_LG, L = 128 / B;
    typedef enum logic [2:0] {IDLE, ASK_R, HAVE_R, NEXT, ASK_A, HAVE_A, ADD, BACK} state_e;
    state_e                     st;
    logic [RAM_LG:0]            x, a0, a;               // line of r, of addend 0, of the next addend; one bit more shows that it is outside
    logic [RAM_LG-1:0]          step;
    logic [8:0]                 left;
    logic [31:0]                all, m;                 // addends that count; those still to come in this line
    logic                       some;                   // this line has had one
    logic [BEAT_LG-1:0]         beat;
    logic [4:0]                 v, vl;                  // beats on their way through the adders; those of the last addend of a line
    logic [4:0][BEAT_LG-1:0]    vb;
    logic [B-1:0][L-1:0][31:0]  acc;
    logic [B-1:0][L-1:0][15:0]  buf_q;
    logic [L-1:0][31:0]         p, q, y;
    logic                       bad;

    function automatic logic [31:0] wide(input logic [15:0] c);
        return c[14:7] == '0 ? '0 : {c, 16'd0};
    endfunction
    function automatic logic [15:0] narrow(input logic [31:0] s);
        automatic logic [15:0] c = s[31:16] + 16'(s[15] && (s[16] || s[14:0] != '0));
        return c[14:7] == '1 ? {c[15], 15'h7F7F} : c;
    endfunction

    logic [RAM_LG:0] a_next;                            // stays outside
    assign a_next  = {1'b0, a[RAM_LG-1:0]} + (RAM_LG+1)'(step) | {a[RAM_LG], RAM_LG'(0)};
    assign c_ready = st == IDLE;
    assign open    = st != IDLE;
    assign r_req   = (st == ASK_R || st == ASK_A) && !bad;
    assign r_addr  = st == ASK_R ? x[RAM_LG-1:0] : a[RAM_LG-1:0];
    assign bad     = (st == ASK_R && x[RAM_LG]) || (st == ASK_A && a[RAM_LG]);
    assign w_req   = st == BACK && v == '0;
    assign w_addr  = x[RAM_LG-1:0];
    assign w_data  = buf_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st    <= IDLE;
            v     <= '0;
            vl    <= '0;
            e_sum <= 1'b0;
        end else begin
            v     <= {v[3:0], st == ADD};
            vl    <= {vl[3:0], st == ADD && m == '0};
            e_sum <= bad;
            unique case (st)
                IDLE:    if (c_valid) st <= ASK_R;
                ASK_R:   if (bad) st <= IDLE; else if (r_gnt) st <= HAVE_R;
                HAVE_R:  st <= NEXT;
                NEXT:    if (m[0]) st <= ASK_A; else if (m == '0) st <= some ? BACK : ADD;      // one step per addend
                ASK_A:   if (bad) st <= IDLE; else if (r_gnt) st <= HAVE_A;
                HAVE_A:  st <= ADD;
                ADD:     if (beat == '1) st <= m == '0 ? BACK : NEXT;
                default: if (w_gnt) st <= left == '0 ? IDLE : ASK_R;
            endcase
        end
    always_ff @(posedge clk) begin
        if (st == IDLE) begin
            x    <= {1'b0, c_d[2 +: 9]};
            left <= c_d[16 +: 9];
            a0   <= {1'b0, c_d[34 +: 9]};
            step <= c_d[50 +: 9];
            all  <= c_d[95:64];
        end
        if (st == ASK_R) begin                          // a line begins
            m    <= all;
            a    <= a0;
            some <= 1'b0;
        end
        if ((st == NEXT && !m[0]) || st == HAVE_A) begin        // one that does not count, one that is there
            m    <= m >> 1;
            a    <= a_next;
            some <= some || st == HAVE_A;
        end
        if (st == BACK && w_gnt) begin
            x    <= x + 1'b1;
            a0   <= a0 + 1'b1;
            left <= left - 1'b1;
        end
        beat <= st == ADD ? beat + 1'b1 : '0;
        vb   <= {vb[3:0], beat};
        // r, then the sums
        if (st == HAVE_R) for (int i = 0; i < 128; i++) acc[i / L][i % L] <= wide(r_data[16*i +: 16]);
        else if (v[3])    acc[vb[3]] <= y;
        // the addend; its places take the rounded sums
        if (st == HAVE_R)      buf_q <= '0;             // for a line without any addend
        else if (st == HAVE_A) buf_q <= r_data;
        else if (vl[4])        for (int i = 0; i < L; i++) buf_q[vb[4]][i] <= narrow(acc[vb[4]][i]);
    end
    for (genvar i = 0; i < L; i++) begin : lane
        always_ff @(posedge clk) begin
            p[i]  <= acc[beat][i];
            q[i]  <= wide(buf_q[beat][i]);
        end
        eng_fadd u_add (.clk, .a(p[i]), .b(q[i]), .y(y[i]));
    end
endmodule
`default_nettype wire
