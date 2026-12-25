// rope_angles: cosine and sine of position * frequency, for 32 frequencies.
//
// A frequency is a fraction of a full turn per position with FW bits, so whole turns drop out of
// the product by themselves. The phase is cut to 16 bits (2 for the quadrant, 14 for the table);
// the table stands for the middle of each step. Largest error of a cosine or sine: 2**-11.8.
// The frequencies (rescaled for long contexts) sit in a small memory outside, two per word.
// Two angles per cycle: 16 cycles for a set, as long as a vector of 128 numbers takes; only
// shorter ones wait for it. The results go out four at a time, as one beat of a vector needs them.
`default_nettype none
module rope_angles #(
    parameter int FW      = 36,                 // even
    parameter int POS_W   = 20,
    parameter int BANK_LG = 3
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire                     start,
    output logic                    ready,
    input  wire  [POS_W-1:0]        pos,
    input  wire  [BANK_LG-1:0]      bank,
    output logic                    f_re,
    output logic [3:0]              f_addr,
    input  wire  [1:0][FW-1:0]      f_data,
    output logic                    we,
    output logic [BANK_LG+2:0]      waddr,
    output logic [3:0][27:0]        wdata,      // per angle {sine < 0, |sine|, cosine < 0, |cosine|}, 12 fraction bits
    output logic                    done        // the last word of a bank is being written
);
    localparam int LAT = 7;
    localparam int DW  = 5;                     // the product is made of parts: digit of the position
    localparam int DN  = (POS_W + DW - 1) / DW; // times half of the frequency
    localparam int FL  = FW / 2;
    logic [LAT:1]               v;
    logic [LAT:1][3:0]          i;
    logic [LAT:1][BANK_LG-1:0]  b;
    logic [2:1][DN-1:0][DW-1:0] p;
    logic                       run;
    logic [3:0]                 n;
    logic [BANK_LG-1:0]         bank0;
    logic [POS_W-1:0]           pos0;
    logic [3:0][27:0]           w7;             // the last two pairs, the newer one on top
    assign ready  = !run || n == '1;
    assign f_re   = run;
    assign f_addr = n;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            run <= 1'b0;
            n   <= '0;
            v   <= '0;
        end else begin
            v <= {v[LAT-1:1], run};
            if (run) n <= n + 1'b1;
            if (start)        run <= 1'b1;
            else if (n == '1) run <= 1'b0;
        end
    always_ff @(posedge clk) begin
        if (start) begin
            pos0  <= pos;
            bank0 <= bank;
        end
        i <= {i[LAT-1:1], n};
        b <= {b[LAT-1:1], bank0};
        p <= {p[1], (DN*DW)'(pos0)};
        w7[1:0] <= w7[3:2];
    end

    for (genvar k = 0; k < 2; k++) begin : angle
        logic [1:0][FL-1:0] f2;
        logic [DN-1:0][1:0][FW-1:0] part3;      // in place, without whole turns
        logic [FW-1:0]      turn;
        logic [15:0]        ph4;
        logic [1:0]         q5, q6;             // quadrant
        logic [7:0]         o5, c5;             // offset inside the table's segment, and its mirror image
        logic [11:0]        ba, bb, ba5, bb5;
        logic [6:0]         sa, sb, sa5, sb5;
        logic [12:0]        a6, b6;             // sine of the angle in its quadrant, and cosine
        always_comb begin
            turn = '0;
            for (int d = 0; d < DN; d++) turn += part3[d][0] + part3[d][1];
        end
        vec_tab_sine u_a (.i( ph4[13:8]), .base(ba), .slope(sa));
        vec_tab_sine u_b (.i(~ph4[13:8]), .base(bb), .slope(sb));
        always_ff @(posedge clk) begin
            f2  <= f_data[k];
            for (int d = 0; d < DN; d++)
                for (int h = 0; h < 2; h++)
                    part3[d][h] <= (FW'(p[2][d]) * FW'(f2[h])) << (DW*d + FL*h);
            ph4 <= turn[FW-1 -: 16];
            {ba5, sa5, bb5, sb5} <= {ba, sa, bb, sb};
            q5  <= ph4[15:14];
            o5  <= ph4[7:0];
            c5  <= ~ph4[7:0];
            a6  <= 13'(({1'b0, ba5, 8'h80} + 21'(sa5) * 21'(o5)) >> 8);
            b6  <= 13'(({1'b0, bb5, 8'h80} + 21'(sb5) * 21'(c5)) >> 8);
            q6  <= q5;
            w7[2+k] <= {q6[1], q6[0] ? b6 : a6, q6[1] ^ q6[0], q6[0] ? a6 : b6};
        end
    end
    assign we    = v[LAT] && i[LAT][0];
    assign waddr = {b[LAT], i[LAT][3:1]};
    assign wdata = w7;
    assign done  = we && i[LAT][3:1] == '1;

    if (FW < 16 || FW % 2 != 0) begin : g_size
        $error("size not supported");
    end
endmodule
`default_nettype wire
