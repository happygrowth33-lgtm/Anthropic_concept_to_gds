// The bound for a late channel: the counters of the channels (weight_stage_far) and the chain that brings them the news (eng_xnet), all real. The streams are open:
// a channel begins with its next part in any cycle in which it knows the part and is not held, and ends it in any later cycle. It wants to store (`want`) or has tokens, as it likes.
//
//   a_count  the counter says how many parts a channel has that are not known to have passed everywhere; it never wraps
//   a_last   once all news have arrived the channel that is last is not held, whatever it wants
//   a_held   and every channel that is AHEAD parts or more before it is held as long as it wants to store a part of the layer in work
//   a_why    a channel is held only if it was AHEAD parts before the last one not longer ago than the news need
//   a_moves  as long as every channel that is not held begins within B cycles and ends within B cycles, the last one moves on within a fixed time: nothing locks up
//
// The slowest channel needs nothing from the others here. That it needs nothing in the engine that a held channel keeps back is shown by formal/late_model.py.
`default_nettype none
module late_chain import eng_pkg::*; #(
    parameter int NCH = 3, parameter int PART_LG = 2, parameter int AHEAD = 1, parameter int B = 2
) (
    input wire            clk, rst_n,
    input wire  [NCH-1:0] begins, ends,         // the stream begins with a part, the last word of the part goes in
    input wire  [NCH-1:0] want, runs            // the part at the head has no tokens; it belongs to the layer in work
);
    localparam int NP = 1 << PART_LG, W = PART_LG + 1, M = PART_LG + 3;     // parts that the dispatcher gives out before the first of them is back; the counter in the RTL; counts here
    localparam int WAY = 2*NCH + 3;             // cycles from the last word of a part to the counters of all channels
    localparam int LONG = WAY + 2*B + 3;
    typedef logic [M-1:0] cnt_t;

    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);

    logic [NCH-1:0]           part, far, busy, known, held, slow;
    logic [NCH-1:0]           runs_q;
    always_ff @(posedge clk) runs_q <= runs;
    logic [NCH:0][EV_W-1:0]   ev;
    logic [NCH:0]             gn;
    logic [NCH-1:0][W-1:0]    lead;
    cnt_t [NCH-1:0]           p, u, g;          // parts that have passed here; news that have left the station towards the dispatcher; news that have come here
    cnt_t                     least;            // parts before the last channel, counted from what the dispatcher knows
    assign ev[NCH] = '0;
    assign gn[0]   = 1'b0;

    for (genvar i = 0; i < NCH; i++) begin : ch
        eng_xnet #(.PART_LG(PART_LG)) u_net (.clk, .rst_n, .last(i == NCH-1), .first(i == 0),
            .dn_v_i('0), .dn_row_i('0), .dn_addr_i('0), .dn_data_i('0), .cm_v_i(1'b0), .cm_op_i('0), .cm_d_i('0),
            .dn_v_o(), .dn_row_o(), .dn_addr_o(), .dn_data_o(), .cm_v_o(), .cm_op_o(), .cm_d_o(),
            .up_v_i('0), .up_q_i('0), .up_row_i('0), .up_addr_i('0), .up_data_i('0), .ev_i(ev[i+1]),
            .up_v_o(), .up_q_o(), .up_row_o(), .up_addr_o(), .up_data_o(), .ev_o(ev[i]), .gn_i(gn[i]), .gn_o(gn[i+1]),
            .g_valid(1'b0), .g_ready(), .g_lane('0), .g_q('0), .g_row('0), .g_addr('0), .g_data('0),
            .pt_valid(), .pt_ready(1'b0), .pt(), .tk_valid(), .tk_ready(1'b0), .tk(), .rj_valid(), .rj_ready(1'b0), .rj(), .rd_valid(), .rd_ready(1'b0), .rd(),
            .ev_part(part[i]), .ev_down('0));
        weight_stage_far #(.W(W)) u_far (.clk, .rst_n, .cfg_ahead(2'(AHEAD)), .ev_part(part[i]), .ev_all(gn[i+1]), .runs(runs[i]), .far(far[i]));
        assign lead[i]  = u_far.lead;
        assign known[i] = cnt_t'(p[i] + cnt_t'(part[i]) - u[0]) < cnt_t'(NP);   // the dispatcher has a place for it since it knows that an old one is through everywhere
        assign held[i]  = want[i] && far[i];

        logic [2:0] idle;                       // cycles in which this channel could have moved on and did not
        assign slow[i] = idle >= 3'(B) && !begins[i] && !ends[i] && (busy[i] || (known[i] && !held[i]));
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                part[i] <= 1'b0; busy[i] <= 1'b0; idle <= '0;
                p[i] <= '0; u[i] <= '0; g[i] <= '0;
            end else begin
                part[i] <= ends[i];             // ev_part is a register, too
                busy[i] <= begins[i] || (busy[i] && !ends[i]);
                idle    <= begins[i] || ends[i] || !(busy[i] || (known[i] && !held[i])) ? '0 : idle == '1 ? idle : idle + 1'b1;
                p[i] <= p[i] + cnt_t'(part[i]);
                u[i] <= u[i] + cnt_t'(ev[i][EV_PART]);
                g[i] <= g[i] + cnt_t'(gn[i+1]);
            end
        always @(posedge clk) begin
            r_begin: assume (!begins[i] || (!busy[i] && known[i] && !held[i]));
            r_end:   assume (!ends[i] || busy[i]);
        end

        // helping: where the news are
        cnt_t from;                             // what comes to this station from behind
        if (i == NCH-1) assign from = p[i];
        else            assign from = u[i+1];
        wire cnt_t p_n = p[i] - u[0], f_n = from - u[0], u_n = u[i] - u[0];
        always @(posedge clk) if (seen && rst_n) begin
            h_join: assert (i == NCH-1 || cnt_t'(u_net.u_e3.d) == cnt_t'(from - p[i]));
            h_pass: assert (cnt_t'(u_n + cnt_t'(ev[i][EV_PART])) == (p_n < f_n ? p_n : f_n));
            h_turn: assert (cnt_t'(g[i] + cnt_t'(gn[i+1])) == (i == 0 ? u[0] : g[i == 0 ? 0 : i-1]));
            h_far:  assert (cnt_t'(p_n + cnt_t'(part[i])) <= cnt_t'(NP) && u_n <= cnt_t'(NP));
            h_busy: assert (!busy[i] || cnt_t'(p_n + cnt_t'(part[i])) < cnt_t'(NP));
            h_way:  assert (cnt_t'(u[0] - g[i]) <= cnt_t'(i + 1));
        end
    end

    // the last channel, by the counts themselves and not by the chain
    always_comb begin
        least = cnt_t'(p[0] + cnt_t'(part[0]) - u[0]);
        for (int i = 1; i < NCH; i++) if (cnt_t'(p[i] + cnt_t'(part[i]) - u[0]) < least) least = cnt_t'(p[i] + cnt_t'(part[i]) - u[0]);
    end
    wire  cnt_t all = u[0] + least;             // parts that have really passed everywhere
    logic [5:0] rest, age;                      // cycles since the last end of a part anywhere, and since the last channel moved on
    cnt_t       all_q;
    cnt_t [WAY:0] was;                          // `all` in the cycles before
    logic       lazy;                           // a channel took longer than B without a reason
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rest <= '0; age <= '0; all_q <= '0; was <= '0; lazy <= 1'b0;
        end else begin
            rest  <= ends != '0 ? '0 : rest == '1 ? rest : rest + 1'b1;
            age   <= all != all_q ? '0 : age == '1 ? age : age + 1'b1;
            all_q <= all;
            lazy  <= lazy || slow != '0;
            was   <= {was[WAY-1:0], all};
        end
    for (genvar i = 0; i < NCH; i++) begin : prove
        wire cnt_t here = p[i] + cnt_t'(part[i]);
        always @(posedge clk) if (seen && rst_n) begin
            a_count: assert (cnt_t'(lead[i]) == cnt_t'(p[i] - g[i]) && cnt_t'(p[i] - g[i]) < cnt_t'(1 << W));
            a_last:  assert (!(rest >= 6'(WAY) && here == all) || !far[i]);
            a_held:  assert (!(rest >= 6'(WAY) && cnt_t'(here - all) >= cnt_t'(AHEAD) && runs_q[i]) || far[i]);
            a_why:   assert (!far[i] || (cnt_t'(p[i] - was[WAY]) >= cnt_t'(AHEAD) && runs_q[i]));
        end
        c_held:  cover property (@(posedge clk) seen && rst_n && held[i] && rest >= 6'(WAY));
        c_full:  cover property (@(posedge clk) seen && rst_n && lead[i] >= W'(NP));
    end
    always @(posedge clk) if (seen && rst_n) a_moves: assert (lazy || slow != '0 || age <= 6'(LONG));
    c_moves: cover property (@(posedge clk) seen && rst_n && !lazy && age == 6'(WAY + B));
endmodule
`default_nettype wire
