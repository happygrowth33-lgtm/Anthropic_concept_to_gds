// hbf_sync_iso: gate at the border of a part that can be in reset, or without supply, while the other side works.
//
// The part's outputs change at any moment when its reset begins, even if both sides have the same clock.
// So `on` falls first, waits until every receiver has seen it, and only then the reset comes (hbf_rst). In the
// layout these gates are the isolation cells: they belong to the side that stays alive.
`default_nettype none
module hbf_sync_iso #(
    parameter int W = 1
) (
    input  wire             on,                 // from a flip-flop of the side that stays alive
    input  wire  [W-1:0]    d,
    output logic [W-1:0]    q
);
    assign q = d & {W{on}};
endmodule
`default_nettype wire
