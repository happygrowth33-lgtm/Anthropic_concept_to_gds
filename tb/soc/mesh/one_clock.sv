// The measure for the rate of the mesh: the same mesh on one clock. Stands in for ss_port when all tiles share one clock and one phase: a register for the wires, the queue
// written with the common clock, credits back through one register. Same depths and the same ports as ss_port, but no ring, no hello, no reset order. For simulation only.
`default_nettype none
module ss_port #(
    parameter int W = 132, parameter int HW = 68, parameter int DEPTH = 10, parameter int OQ = 4, parameter int RING = 6, parameter int SLICE = 128, parameter int AGE_PS = 0
) (
    input  wire             clk, rst_n,
    input  wire             t_valid,
    output wire             t_ready,
    input  wire  [W-1:0]    t_d,
    output wire             a_valid,
    output wire  [HW-1:0]   a_h,
    output wire             r_valid,
    input  wire             r_pop,
    output wire  [W-1:0]    r_d,
    output wire             lo_clk,
    output logic            lo_v, lo_cr,
    output logic [W-1:0]    lo_d,
    input  wire             li_clk, li_v, li_cr,
    input  wire  [W-1:0]    li_d,
    input  wire  [2:0]      start,
    output wire  [7:0]      stat
);
    // to the neighbour: a queue of OQ - 1 words and the register of the wires
    logic [W-1:0] oq [OQ-1];
    int unsigned  on, ow, orp, cred;
    wire          go = on != 0 && (cred != 0 || li_cr);
    assign t_ready = on < OQ - 1;
    assign lo_clk  = ~clk;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            on <= 0; ow <= 0; orp <= 0; cred <= DEPTH; lo_v <= 1'b0;
        end else begin
            on   <= on + 32'(t_valid && t_ready) - 32'(go);
            if (t_valid && t_ready) ow <= ow == OQ - 2 ? 0 : ow + 1;
            if (go) orp <= orp == OQ - 2 ? 0 : orp + 1;
            cred <= cred + 32'(li_cr) - 32'(go);
            lo_v <= go;
        end
    always_ff @(posedge clk) begin
        if (t_valid && t_ready) oq[ow] <= t_d;
        if (go) lo_d <= oq[orp];
    end
    // from the neighbour
    logic [W-1:0] iq [DEPTH];
    int unsigned  n, iw, ir;
    assign a_valid = li_v;
    assign a_h     = li_d[W-1 -: HW];
    assign r_valid = n != 0;
    assign r_d     = iq[ir];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            n <= 0; iw <= 0; ir <= 0; lo_cr <= 1'b0;
        end else begin
            n     <= n + 32'(li_v) - 32'(r_pop);
            if (li_v)  iw <= iw == DEPTH - 1 ? 0 : iw + 1;
            if (r_pop) ir <= ir == DEPTH - 1 ? 0 : ir + 1;
            lo_cr <= r_pop;
        end
    always_ff @(posedge clk) if (li_v) iq[iw] <= li_d;
    assign stat = 8'h40;
    a_room: assert property (@(posedge clk) disable iff (!rst_n) li_v |-> n < DEPTH) else $error("one_clock: queue overflows");
endmodule
`default_nettype wire
