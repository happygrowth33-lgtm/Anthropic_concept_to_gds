// hbf_route_join: answers of the flash path, of the ADMIN commands and of the refusals of
// hbf_route become one stream. Bursts are never mixed.
//
// Flash has the grant by default, so that its bursts follow each other without a gap. One
// of the others gets it at the end of a burst, for one burst, and gives it back: nobody can be
// shut out. The grant is a register, no input reaches an output within a cycle.
`default_nettype none
module hbf_route_join #(
    parameter int W = 8
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 drop,           // throw everything away (link was lost)

    input  wire  [2:0]          i_valid,        // 0 flash, 1 ADMIN, 2 refused in here
    output logic [2:0]          i_ready,
    input  wire  [2:0]          i_last,
    input  wire  [2:0][W-1:0]   i_data,
    output logic [2:0]          i_end,          // the last beat of a burst was taken

    output logic                o_valid,
    input  wire                 o_ready,
    output logic [W-1:0]        o_data,
    output logic                o_left          // something stands in here, also while it is thrown away
);
    logic [2:0]   sel;                          // one-hot
    logic         q_ready, q_valid, take, mid;
    logic [W-1:0] mix;
    always_comb begin
        mix = '0;
        for (int i = 0; i < 3; i++) mix |= i_data[i] & {W{sel[i]}};
    end
    assign take    = |(i_valid & sel) && q_ready;
    assign i_ready = sel & {3{q_ready}};
    assign i_end   = i_valid & i_ready & i_last;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            sel <= 3'b001;
            mid <= 1'b0;
        end else begin
            if (take) mid <= !(|(i_last & sel));
            if (take ? |(i_last & sel) : !mid) begin    // between two bursts from the next cycle on
                if (!sel[0])          sel <= take ? 3'b001 : sel;
                else if (i_valid[1])  sel <= 3'b010;
                else if (i_valid[2])  sel <= 3'b100;
            end
        end

    hbf_fifo #(.W(W), .LG(1)) u_out (
        .clk, .rst_n, .i_valid(|(i_valid & sel)), .i_ready(q_ready), .i_data(mix),
        .o_valid(q_valid), .o_ready(o_ready || drop), .o_data);
    assign o_valid = q_valid && !drop;
    assign o_left  = q_valid;
endmodule
`default_nettype wire
