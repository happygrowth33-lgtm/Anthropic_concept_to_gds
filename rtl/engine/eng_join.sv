// eng_join: passes an event on once this channel and all channels behind it have had it.
//
// The channels do the same things in the same order, each at its own time. Every station of the
// chain compares its channel with those behind it: d counts how far they are ahead. A pulse leaves
// whenever the slower side catches up by one.
`default_nettype none
module eng_join #(parameter int W = 4) (        // the two sides differ by less than 2**(W-1) events
    input  wire  clk,
    input  wire  rst_n,
    input  wire  last,                          // constant: no channel behind this one
    input  wire  me,
    input  wire  up,
    output logic dn
);
    logic signed [W-1:0] d;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            d  <= '0;
            dn <= 1'b0;
        end else begin
            if (!last) d <= d + W'(up) - W'(me);
            dn <= last ? me : (me && up) || (me && d > 0) || (up && d < 0);
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_range: assert property (@(posedge clk) disable iff (!rst_n) !(d == {1'b0, {(W-1){1'b1}}} && up && !me) && !(d == {1'b1, {(W-1){1'b0}}} && me && !up));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
