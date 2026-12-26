// link_hello: how the two ends of a link find each other after the reset, over the credit wire alone.
//
// A credit that arrives at a tile that is still in reset would be lost, and the link would stand still for ever. So a port says hello first:
//   long pulses  (PER/2 ones, then zeros, period PER)    I am awake, I do not hear you yet
//   short pulses (one one, then zeros, same period)      I hear you
//   a row of ones, longer than any pulse                 my credits, from here on every one counts
// The credits start only when the other side has been heard saying "I hear you" (or sends its credits already, which means the same). A sender has
// no word to send before it has a credit, so no word can arrive early either. Tiles may leave the reset in any order and at any distance.
// The pulses begin at the same place of the period all the time: ss_port also takes the start of its ring from there.
`default_nettype none

module hello_tx #(
    parameter int PER   = 6,
    parameter int DEPTH = 10                    // credits at the start; at least PER/2 + 2
) (
    input  wire             clk,
    input  wire             rst_n,
    output logic [PER-1:0]  cy,                 // own cycle modulo PER, one hot
    input  wire             hear,               // the own receiver runs
    input  wire             heard,              // the other side hears us
    output logic            open,               // our credits go out, words may arrive
    input  wire             give,               // one place of the queue has become free
    output logic            cr_o                // the wire, a register
);
    localparam int OW = $clog2(DEPTH + 1);
    logic          hq;                          // short pulses
    logic [OW-1:0] owed;                        // credits of the start that are not out yet
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cy   <= PER'(1);
            hq   <= 1'b0;
            open <= 1'b0;
            owed <= OW'(DEPTH);
            cr_o <= 1'b0;
        end else begin
            cy <= {cy[PER-2:0], cy[PER-1]};
            if (cy[PER-1]) begin                // only whole pulses
                hq   <= hear;
                open <= open | (hq & heard);
            end
            if (open && owed != '0 && !give) owed <= owed - 1'b1;
            cr_o <= open ? give | (owed != '0) : hq ? cy[0] : |cy[PER/2-1:0];
        end
endmodule

// hello_rx: the other half. Two short pulses in a row count as "I hear you". One would do: ports and stations hold their clock back during their
// reset (link_clk), and the first pulse counts only after a zero, so none arrives cut.
module hello_rx #(
    parameter int PER = 6
) (
    input  wire  clk,
    input  wire  rst_n,
    input  wire  en,                            // c means something
    input  wire  c,
    output logic heard,
    output logic up,                            // credits have come
    output wire  first,                         // with this bit it is clear that credits come: PER/2 + 1 of them so far
    output wire  cr                             // one more credit
);
    localparam int LW = $clog2(PER/2 + 1);
    logic          armed;                       // a zero has been seen, so the next pulse is seen from its start
    logic          one;                         // the last pulse was short
    logic [LW-1:0] len;
    assign first = en & !up & c & (len == LW'(PER/2));
    assign cr    = up & c;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            armed <= 1'b0;
            one   <= 1'b0;
            len   <= '0;
            heard <= 1'b0;
            up    <= 1'b0;
        end else if (en && !up) begin
            if (!c) begin
                armed <= 1'b1;
                len   <= '0;
                if (len != '0) one <= len == LW'(1);
                if (len == LW'(1) && one) heard <= 1'b1;
            end else if (first) begin
                up    <= 1'b1;
                heard <= 1'b1;
            end else if (armed) len <= len + 1'b1;
        end
endmodule
`default_nettype wire
