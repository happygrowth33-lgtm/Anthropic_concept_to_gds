// soc_half: the controller runs with half the clock of its node. This stage makes that clock and carries words of the second plane from one to the other.
//
//   clk      _|1|_|2|_|3|_|4|_|5|_        clk_h rises with an odd edge of clk and falls with an even one
//   clk_h    _|   |___|   |___|   |_
//
//   network -> unit    the register behind the network changes only when clk_h falls: it stands still for 1 ns before and after the edge that reads it
//   unit -> network    a word is taken at the rising edge of clk_h, together with the edge at which the unit moves on; `ready` too changes only when clk_h falls
//
// Both clocks have one source and one period in common, so nothing is synchronised here: these are ordinary paths of 1 ns (into the unit) and 2 ns (out of
// it) for the timing analysis, with clk_h as a clock divided by two. One word per cycle of clk_h each way.
`default_nettype none
module soc_half #(
    parameter int W = 634
) (
    input  wire             clk,            // of the node
    input  wire             rst_n,          // released in step with clk
    output wire             clk_h,          // for the unit
    output wire             rst_h_n,        // for the unit, released in step with clk_h
    // node: as at mesh_end
    output logic            i_valid,
    input  wire             i_ready,
    output logic [W-1:0]    i_d,
    input  wire             o_valid,
    output wire             o_ready,
    input  wire  [W-1:0]    o_d,
    // unit, clock clk_h
    input  wire             si_valid,
    output logic            si_ready,
    input  wire  [W-1:0]    si_d,
    output logic            so_valid,       // always taken
    output logic [W-1:0]    so_d
);
    logic div;                              // the clock itself; 1: the next edge of clk is one with which clk_h falls
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) div <= 1'b0;
        else        div <= !div;
    assign clk_h = div;
    soc_rst u_rst (.clk(clk_h), .rst_ni(rst_n), .rst_no(rst_h_n));

    assign o_ready = div && rst_h_n;        // a word that comes before the unit has left its reset waits in the network
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)   so_valid <= 1'b0;
        else if (div) so_valid <= o_valid && rst_h_n;
    always_ff @(posedge clk) if (div && o_valid) so_d <= o_d;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {i_valid, si_ready} <= '0;
        else if (div) begin
            if (i_ready) i_valid <= 1'b0;
            si_ready <= !i_valid || i_ready;
        end else i_valid <= (i_valid && !i_ready) || (si_valid && si_ready);
    always_ff @(posedge clk) if (!div && si_valid && si_ready) i_d <= si_d;
endmodule
`default_nettype wire
