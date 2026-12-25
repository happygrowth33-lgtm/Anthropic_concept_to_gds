// The single functions. Those with a small input space run through all of it on their own
// and write their results to files; the others have ports for cocotb.
`default_nettype none
module tb_fn (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 go,
    output logic                done,
    input  wire  signed [5:0]   cfg_exp,
    input  wire  [57:0]         fix_a,
    output logic [15:0]         fix_y,          // 58 bits, 20 after the point, to BF16
    input  wire  [51:0]         fix_b,
    output logic [19:0]         fix_z,          // 52 bits, 18 after the point, to 12 bits of significand
    input  wire  [15:0]         q_s,
    input  wire  [159:0]        q_e,
    input  wire  [255:0]        q_m,
    output logic [71:0]         q_y
);
    vec_fix2f #(.IW(58), .FR(20), .MW(8))  u_a (.clk, .exp_i(cfg_exp), .a(fix_a), .y(fix_y));
    vec_fix2f #(.IW(52), .FR(18), .MW(12)) u_b (.clk, .exp_i(cfg_exp), .a(fix_b), .y(fix_z));
    fp4_quant u_q (.clk, .s(q_s), .e(q_e), .m(q_m), .q(q_y));

    // -------------------------------------------------- all inputs, one per cycle
    localparam int CNT = 22;
    logic [CNT-1:0] n;
    logic [15:0]    silu;
    logic           neg;
    logic [7:0]     sn;
    logic [12:0]    sq;
    vec_silu u_silu (.clk, .x(n[15:0]), .y(silu));
    vec_sigmoid #(.MW(12)) u_sig (.clk, .x(n[19:0]), .neg, .n(sn), .q(sq));

    // Root: 15 bits below the leading one count, at each of 38 places of the leading one.
    logic [37:0]    ra;
    logic [13:0]    rr;
    logic [5:0]     rh;
    assign ra = 38'(({38'(1), n[14:0]}) << n[20:15] >> 15);
    vec_rsqrt #(.W(38)) u_rsq (.clk, .a(ra), .r(rr), .h(rh));

    // E4M3: 10 bits of significand, exponents -16 .. 15, both signs
    logic [7:0]     e8;
    vec_e4m3 #(.MW(10)) u_e8 (.clk, .s(n[14]), .e(10'(n[13:9]) - 10'd16), .m({1'b1, n[8:0]}), .y(e8));

    // Angles: position 1 and the phase itself as the frequency
    logic           ar, awe;
    logic [3:0]     fa;
    logic [1:0][35:0] fd;
    logic [5:0]     aw;
    logic [3:0][27:0] ad;
    rope_angles u_ang (.clk, .rst_n, .start(go && n < 1 << 15 && ar), .ready(ar), .pos(20'd1), .bank('0),
                       .f_re(), .f_addr(fa), .f_data(fd), .we(awe), .waddr(aw), .wdata(ad), .done());
    logic [10:0]    turns;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) turns <= '0;
        else if (fa == '1) turns <= turns + 1'b1;
    always_ff @(posedge clk) fd <= {turns, fa, 1'b1, 20'd0, turns, fa, 1'b0, 20'd0};

    int    f_silu, f_sig, f_rsq, f_e8, f_ang;
    string work;
    initial begin
        if (!$value$plusargs("work=%s", work)) work = ".";
        f_silu = $fopen({work, "/silu.hex"}, "w");
        f_sig  = $fopen({work, "/sigmoid.hex"}, "w");
        f_rsq  = $fopen({work, "/rsqrt.hex"}, "w");
        f_e8   = $fopen({work, "/e4m3.hex"}, "w");
        f_ang  = $fopen({work, "/angles.hex"}, "w");
    end
    localparam int END = 38 << 15;
    assign done = n == CNT'(END + 16);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) n <= '0;
        else if (go && !done) begin
            n <= n + 1'b1;
            if (n >= 7 && n < CNT'(7 + (1 << 16))) $fdisplay(f_silu, "%h", silu);
            if (n >= 4 && n < CNT'(4 + (1 << 20))) $fdisplay(f_sig, "%h %h %h", neg, sn, sq);
            if (n >= 3 && n < CNT'(3 + END))       $fdisplay(f_rsq, "%h %h", rr, rh);
            if (n >= 2 && n < CNT'(2 + (1 << 15))) $fdisplay(f_e8, "%h", e8);
            if (awe)
                for (int i = 0; i < 4; i++) $fdisplay(f_ang, "%h %h", ad[i][27:14], ad[i][13:0]);
            if (n == CNT'(END + 15)) begin
                $fclose(f_silu);
                $fclose(f_sig);
                $fclose(f_rsq);
                $fclose(f_e8);
                $fclose(f_ang);
            end
        end
endmodule
`default_nettype wire
