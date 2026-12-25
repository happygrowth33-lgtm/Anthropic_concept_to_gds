// hbf_rr: the choice is one of the requests, it is the first one behind the last request that was served, and nobody
// waits longer than one round.
//
// LATE = 0: `done` comes in the cycle of the choice. LATE = 1: it comes later, for a choice that was shown since the
// `done` before. A request that rises after such a choice can be passed over once, so the bound is one higher.
// Where `done` is tied to 0 the choice is a fixed order, the lowest number first: no fairness there.
`default_nettype none
module rr_props #(parameter int N = 4, parameter int LATE = 0) (
    input wire                 clk, rst_n,
    input wire [N-1:0]         req, behind,
    input wire                 any, done,
    input wire [$clog2(N)-1:0] idx, done_idx
);
    localparam int LG = $clog2(N);
    typedef logic [LG-1:0] ix_t;
    logic        seen, pick;
    ix_t         j, j_open;                             // any one of them: open during the reset, the same from then on
    ix_t         last;                                  // the last one served
    logic        ch_v, ch_old;                          // LATE: a choice waits for its `done`; it is older than request j
    ix_t         ch_i;
    logic [LG:0] others;                                // served while j has been waiting
    initial seen = 1'b0;
    always_ff @(posedge clk) begin
        if (!rst_n) {seen, j} <= {1'b1, j_open};
    end
    wire ix_t  dj = j - last - ix_t'(1), di = idx - last - ix_t'(1);        // places behind the last one served
    wire       waits = req[j] && !(done && done_idx == j);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            last <= '1; others <= '0; ch_v <= 1'b0; ch_old <= 1'b0;
        end else begin
            if (done) last <= done_idx;
            if (!waits)    others <= '0;
            else if (done) others <= others + 1'b1;
            if (done)                       ch_v <= 1'b0;
            else if (!ch_v && any && pick) {ch_v, ch_old} <= {1'b1, !req[j]};
            if (ch_v && !req[j])            ch_old <= 1'b1;
        end
    always_ff @(posedge clk) if (!ch_v && any && pick) ch_i <= idx;

    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        if (seen && rst_n) begin
            if (LATE == 0) r_done: assume (!done || (any && done_idx == idx));
            else           r_late: assume (!done || (ch_v && done_idx == ch_i));
            a_any:   assert (any == (req != '0));
            a_one:   assert (!any || req[idx]);
            a_first: assert (!(any && req[j]) || di <= dj);
            a_fair:  assert (others <= (LG+1)'(N - 1 + LATE));
            c_worst: cover (others == (LG+1)'(N - 1 + LATE));
            h_mask:  assert (behind == ({N{1'b1}} << (LG+1)'({1'b0, last} + 1'b1)));
            if (LATE == 0) h_sum: assert (others == '0 || (LG+1)'(others + dj) <= (LG+1)'(N - 1));
            else begin
                h_sum1: assert (others == '0 || (LG+2)'(others) + (LG+2)'(dj) <= (LG+2)'(N));
                h_old:  assert (!(ch_v && ch_old) || others == '0);
                h_near: assert (!(ch_v && !ch_old && req[j] && others != '0) || ix_t'(ch_i - last - ix_t'(1)) <= dj);
                h_nr2:  assert (!(ch_v && !ch_old) || ix_t'(ch_i - last - ix_t'(1)) <= dj);
            end
        end
    end
endmodule
bind hbf_rr rr_props #(.N(N), .LATE(`LATE)) u_props (.*);
`default_nettype wire
