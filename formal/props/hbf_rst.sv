// hbf_rst, one channel: a reset that the pins did not ask for has a request that came after the last reset of this part
// (2.8: never two resets for one, never one that was already served by the pass before); every request is served, in a
// limited time; the host has its time for the answer; nothing is reported that has not happened.
//
// A request: rq_valid rises, its type stands one cycle later (the bits cross a clock boundary and may be skewed by a cycle).
// In the cycle in which a reset ends a request may be served by it or by one more: both are allowed.
`default_nettype none
module rst_props #(
    parameter int NCH = 1, parameter int T_ANSWER = 5, parameter int T_CUT = 2, parameter int T_RESET = 3, parameter int T_DRAIN = 7,
    parameter int T_PART = 3                            // so many cycles later at most the parts tell of a change of their reset
) (
    input wire                clk, aon_rst_n, bd_off,
    input wire [NCH-1:0]      rq_valid, quiet, adp_on, link_on, ch_on, phy_rst_n, adp_rst_n, link_rst_n, ch_rst_n,
    input wire [NCH-1:0][1:0] rq_type,
    input wire [NCH-1:0][2:0] cause
`ifndef OLD_RTL
    , input wire [NCH-1:0][2:0] part_rst_n
`endif
);
    localparam logic [9:0] LONG = 10'(2 * (3 * (T_ANSWER + 2) + T_DRAIN + 4 * T_CUT + T_RESET + T_PART + 6));
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!aon_rst_n) seen <= 1'b1;
    wire [2:0] on = {ch_on[0], link_on[0], adp_on[0]}, rn = {ch_rst_n[0], link_rst_n[0], adp_rst_n[0]};
`ifdef OLD_RTL
    wire [2:0] told = rn;                               // the old one does not ask
`else
    wire [2:0] told = part_rst_n[0];
`endif

    logic       rv_q, came;                             // the edge was one cycle ago: the type stands now
    logic [2:0] asks, asks_q, on_q, rn_q, just, must;   // parts, {ch, link, adp}
    logic [2:0] rise, fall;
    logic       pin, took;                              // the pins had a part in it; the commands under way did not end in time
    logic [9:0] drain, wait_n;                          // cycles of waiting for them, for the end of a request
    logic [2:0][3:0] since, same;                       // cycles since the first request for this part, since its reset has changed
    logic [2:0] cause_q, told_q;
    always_comb unique case (rq_type[0])
        2'b00:   asks = {3{came}} & 3'b001;
        2'b01:   asks = {3{came}} & 3'b011;
        2'b10:   asks = {3{came}} & 3'b111;
        default: asks = 3'b000;
    endcase
    assign rise = rn & ~rn_q;
    assign fall = rn_q & ~rn;
    wire [2:0] off = on_q & ~on;
    logic [2:0] steady;                                 // the reset has not changed for T_PART cycles
    always_comb for (int p = 0; p < 3; p++) steady[p] = same[p] >= 4'(T_PART) && rn[p] == rn_q[p];
    always_ff @(posedge clk or negedge aon_rst_n)
        if (!aon_rst_n) begin
            rv_q <= 1'b0; came <= 1'b0; asks_q <= '0; on_q <= '0; rn_q <= '0; just <= '0; must <= '0; pin <= 1'b1; took <= 1'b0;
            drain <= '0; wait_n <= '0; since <= '0; same <= '0; cause_q <= '0; told_q <= '0;
        end else begin
            rv_q   <= rq_valid[0];
            came   <= rq_valid[0] && !rv_q;
            asks_q <= asks;
            on_q   <= on;
            rn_q   <= rn;
            cause_q <= cause[0];
            told_q <= told;
            just   <= asks | asks_q | (just & ~rise);
            must   <= asks | (must & (rn | told));      // served when the part is in reset after the request
            pin    <= bd_off || (pin && !rise[0]);
            drain  <= on == 3'b101 ? drain + 10'(drain != '1) : '0;
            took   <= (on_q == 3'b101 && !on[2] && drain >= 10'(T_DRAIN)) || (took && !rise[2]);
            wait_n <= must == '0 ? '0 : wait_n + 10'(wait_n != '1);
            for (int p = 0; p < 3; p++) begin
                since[p] <= !just[p] ? '0 : since[p] + 4'(since[p] != '1);
                same[p]  <= rn[p] != rn_q[p] ? 4'd1 : same[p] + 4'(same[p] != '1);
            end
        end
    // the type does not change while it is looked at; the old one looks when the time for the answer is over
    logic [1:0] ty_q;
    always_ff @(posedge clk) ty_q <= rq_type[0];

    always @(posedge clk) begin
        if (!seen) r_reset: assume (!aon_rst_n);
`ifdef OLD_RTL
        r_type: assume (rq_type[0] == ty_q && rq_type[0] != 2'b11);
        r_calm: assume (!came || on == '1);             // no request once a reset has begun: the second one comes during the answer
`else
        r_told: assume (!seen || ((steady & (told ^ rn)) == '0));
`endif
        if (seen && aon_rst_n) begin
            a_why:   assert (fall == '0 || pin || (fall[2] ? just[2] || (just[1] && took) : fall[1] ? just[1] : just[0]));
            // for the adapter alone the time of a 01 counts, too: a 00 that comes later goes along with it and gets no time of its own
            a_time:  assert (off == '0 || pin || bd_off || (off[2] ? since[2] >= 4'(T_ANSWER) || (just[1] && on_q == 3'b101 && drain >= 10'(T_DRAIN))
                                                                   : since[1] >= 4'(T_ANSWER) || (!off[1] && since[0] >= 4'(T_ANSWER))));
            a_serve: assert (wait_n < LONG);
            a_nest:  assert ((rn[1] || !rn[0]) && (rn[2] || !rn[1]));
            a_told:  assert (cause[0] == cause_q || (!told_q[0] && (cause[0] == 3'd4 || !told_q[1])
                                                     && (cause[0] == 3'd4 || cause[0] == 3'd5 || !told_q[2])));
            c_two:   cover (!pin && came && just != '0 && rn == '1 && on == '1);            // a second request during the answer
            c_ch:    cover (fall == 3'b111 && !pin);
            c_link:  cover (fall == 3'b011 && !pin);
            c_adp:   cover (fall == 3'b001 && !pin);
            c_took:  cover (fall == 3'b111 && !pin && !just[2]);                            // 01 has taken the channel along
        end
    end
endmodule
bind hbf_rst rst_props #(.NCH(NCH), .T_ANSWER(T_ANSWER), .T_CUT(T_CUT), .T_RESET(T_RESET), .T_DRAIN(T_DRAIN)
`ifdef PART_TIME
    , .T_PART(`PART_TIME)
`endif
    ) u_props (.*);
`default_nettype wire
