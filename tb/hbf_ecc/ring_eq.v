// Formal check of the data ring of bch_dec against the shift register it replaces, by induction (7 steps), with free valid bits and a reset at any time:
//   yosys -p "read_verilog ring_eq.v; prep -top ring_eq; opt -full; sat -tempinduct -seq 1 -maxsteps 14 -set-at 1 rst_n 0 -prove ok 1 -prove one 1 -verify"
// Taking v[6:1] for v in the step of the place (the ring stops while the last word waits) makes it fail.
// The data line of bch_dec for one bit, twice: the shift register of the repository and the ring of version 3, on the same v and c1.
// All bits have the same controls, so one bit stands for all 512. ok: whenever a word is in stage 8, both give the same bit.
module ring_eq (input clk, input rst_n, input i_v, input i_d, output ok, output one);
    reg [8:1] v; reg c1;
    always @(posedge clk) if (!rst_n) v <= 0; else v <= {v[7:1], i_v};
    always @(posedge clk) if (i_v) c1 <= i_d;
    reg [8:2] s; integer k;
    always @(posedge clk) begin
        if (v[1]) s[2] <= c1;
        for (k = 3; k <= 8; k = k + 1) if (v[k-1]) s[k] <= s[k-1];
    end
    reg [8:2] data; reg [6:0] place; reg data8; integer e;
    always @(posedge clk) if (!rst_n) place <= 7'd1; else if (v != 0) place <= {place[5:0], place[6]};
    always @(posedge clk) for (e = 0; e < 7; e = e + 1) if (v[1] && place[e]) data[2+e] <= c1;
    always @* begin data8 = 0; for (e = 0; e < 7; e = e + 1) data8 = data8 | (data[2+e] & place[e]); end
    assign one = place != 0 && (place & (place - 7'd1)) == 0;
    assign ok = !v[8] || data8 == s[8];
endmodule
