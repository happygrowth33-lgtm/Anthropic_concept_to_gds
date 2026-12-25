// vec_sigmoid: sigmoid(-|x|) as q * 2**(-13-n), to 2**-9.8 of its value for every x.
//
//   t = |x| * log2(e), cut to 11 fraction bits; n its integer part, f its fraction
//   q = 2**-f / (1 + 2**-(n+f)) * 2**13, straight lines over eighths of f, own line set for n = 0..10
//
// The large and the small end need no extra care: q stays between 1/3 and 1.
// sigmoid(x) for x > 0 is 1 - sigmoid(-x); that and SiLU are left to the user.
// Four cycles, one result per cycle. x: exponent 0 is zero, infinity counts as a large number.
`default_nettype none
module vec_sigmoid #(
    parameter int MW = 8                        // significand of x, hidden one included
) (
    input  wire                 clk,
    input  wire  [MW+7:0]       x,
    output logic                neg,            // x < 0
    output logic [7:0]          n,              // 255: |x| >= 128
    output logic [12:0]         q
);
    localparam logic [17:0] LOG2E = 18'd189097; // log2(e) * 2**17, printed by gen_tables.py
    localparam int PW = MW + 18;

    logic [MW-1:0] m;
    logic [7:0]    e1, back;
    logic [MW+8:0] lo1, hi1;                    // the product in two halves
    logic [PW-1:0] p;
    logic [3:1]    s;
    logic [18:0]   t2;
    assign m    = {1'b1, x[MW-2:0]};
    assign p    = PW'(lo1) + {hi1, 9'd0};
    assign back = 8'd133 - e1;                  // 133: |x| in 64..128; exponent 0 gives t = 0 by itself
    always_ff @(posedge clk) begin
        e1  <= x[MW-1 +: 8];
        lo1 <= m * LOG2E[8:0];
        hi1 <= m * LOG2E[17:9];
        t2  <= e1 > 8'd133 ? '1 : back > 8'd18 ? '0 : p[PW-1 -: 19] >> back[4:0];
        s   <= {s[2:1], x[MW+7]};
        neg <= s[3];
    end

    logic [12:0] base, base3;
    logic [9:0]  slope, slope3;
    logic [7:0]  low3, n3;
    vec_tab_sigmoid u_tab (.i({t2[14:11] | {4{t2[18:15] != '0}}, t2[10:8]}), .base, .slope);
    always_ff @(posedge clk) begin
        n3     <= t2[18:11];
        low3   <= t2[7:0];
        base3  <= base;
        slope3 <= slope;
        n      <= n3;
        q      <= 13'(({base3, 8'h80} - 21'(slope3) * 21'(low3)) >> 8);
    end
endmodule
`default_nettype wire
