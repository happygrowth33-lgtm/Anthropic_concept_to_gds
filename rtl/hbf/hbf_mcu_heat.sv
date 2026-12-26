// hbf_mcu_heat: temperatures of the core dies (specification 8.6, code 0x15: one value per die) beside the one that the die has today (tj).
//
// A circuit finds the hottest one, so the heat control of the channels (hbf_therm) and CATTRIP follow it without any program. The program can only
// add to it: what the channels see is the largest of tj, the hottest core die and `lift`. Nothing here can make it smaller than tj.
// Without sensors at `ts` (valid = 0) and with lift = 0 the way of tj is a comparison with 0: the same value in the same cycle.
//
// A sensor turns its bit 9 with every new value. One that has been valid once and has not turned it for LIFE to 2 x LIFE cycles is silent.
`default_nettype none
module hbf_mcu_heat #(
    parameter int NTS  = 16,
    parameter int LIFE = 10_000_000                         // 50 to 100 ms at 100 to 200 MHz; a new value is due every ms
) (
    input  wire                     clk,                    // reference clock
    input  wire                     rst_n,
    input  wire  [7:0]              tj,                     // 0.5 C per step
    input  wire  [NTS-1:0][9:0]     ts,                     // [7:0] value, [8] valid, [9] turns; any clock, each stands for at least 64 cycles
    input  wire  [7:0]              lift,
    output logic [7:0]              tj_out,
    output logic [NTS-1:0][9:0]     seen,                   // as ts
    output logic [NTS-1:0]          silent,
    output logic [7:0]              top,                    // hottest core die, 0 without any
    output logic [4:0]              who
);
    localparam int N_W = NTS > 1 ? $clog2(NTS) : 1;
    // One after the other, eight cycles each: the choice, two flip-flops against the other clock, then the same value twice.
    logic [N_W-1:0]             i, best_i;
    logic [2:0]                 t;
    logic [9:0]                 pick, s, s_q;
    logic [7:0]                 best;
    logic [NTS-1:0]             got, was;                   // a new value in this period; valid since the reset
    logic [$clog2(LIFE+1)-1:0]  life;
    logic                       take, fresh;
    always_ff @(posedge clk) begin
        pick <= ts[i];
        s_q  <= s;
    end
    hbf_sync #(.W(10)) u_s (.clk, .rst_n, .d(pick), .q(s));
    assign take  = t == 3'd7 && s == s_q;
    assign fresh = take && s[9] != seen[i][9];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            i <= '0; t <= '0; seen <= '0; silent <= '0; got <= '0; was <= '0; life <= '0; best <= '0; best_i <= '0; top <= '0; who <= '0;
        end else begin
            t <= t + 1'b1;
            if (take) seen[i] <= s;
            if (take && s[8]) was[i] <= 1'b1;
            if (fresh) got[i] <= 1'b1;
            if (&t) begin
                i <= int'(i) == NTS - 1 ? '0 : i + 1'b1;
                if (int'(i) == NTS - 1) begin                   // a round is over: its result, with the last one
                    {top, who}     <= hotter(seen[i], best) ? {seen[i][7:0], 5'(i)} : {best, 5'(best_i)};
                    {best, best_i} <= '0;
                end else if (hotter(seen[i], best)) {best, best_i} <= {seen[i][7:0], i};
            end
            life <= int'(life) == LIFE - 1 ? '0 : life + 1'b1;
            if (int'(life) == LIFE - 1) begin
                got <= '0;
                for (int k = 0; k < NTS; k++) silent[k] <= was[k] && !got[k];
            end
        end
    function automatic logic hotter(input logic [9:0] a, input logic [7:0] b);
        return a[8] && a[7:0] > b;
    endfunction
    logic [7:0] own;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) own <= '0;
        else        own <= top > lift ? top : lift;
    assign tj_out = tj > own ? tj : own;
endmodule
`default_nettype wire
