// Two ss_port back to back: whatever the units do on both sides, no input queue overflows, no credit is lost or invented, no word leaves without one. For prove.py link.
//
// All registers run on one clock here, so the phase is at rest and the ring is always four entries ahead; what a moving phase does is the matter of link.cpp.
// STEADY = 0: from the reset on, both sides released at any time of the first cycles. Alone, a side repeats itself every RING cycles, so later releases bring nothing new.
// STEADY = 1: any state in which both sides are up and h_* hold, for all times.
`default_nettype none
module prove_link #(
    parameter bit STEADY = 0, parameter int DEPTH = 12, parameter int OQ = 4, parameter int RING = 6, parameter int W = 3, parameter int HW = 1, parameter int LATEST = 16, parameter int WITHIN = 48
) (
    input wire               clk,
    input wire [1:0]         rst_ni, t_valid, take,
    input wire [1:0][W-1:0]  t_d
);
    localparam int NW = $clog2(DEPTH + 1) + 2, AHEAD = 4;
    wire [1:0] rst_no, t_ready, a_valid, r_valid, lo_v, lo_cr, open, up, hear, runs;
    wire [1:0][W-1:0]    lo_d;
    wire [1:0][RING-1:0] ring_v, ring_c, rp, wp;
    wire [1:0][NW-1:0]   cred, n, owed;
    for (genvar s = 0; s < 2; s++) begin : g
        soc_rst u_rst (.clk, .rst_ni(rst_ni[s]), .rst_no(rst_no[s]));
        ss_port #(.W(W), .HW(HW), .DEPTH(DEPTH), .OQ(OQ), .RING(RING)) u (
            .clk, .rst_n(rst_no[s]), .t_valid(t_valid[s]), .t_ready(t_ready[s]), .t_d(t_d[s]), .a_valid(a_valid[s]), .a_h(), .r_valid(r_valid[s]), .r_pop(r_valid[s] & take[s]), .r_d(),
            .lo_clk(), .lo_v(lo_v[s]), .lo_cr(lo_cr[s]), .lo_d(lo_d[s]), .li_clk(clk), .li_v(lo_v[1-s]), .li_cr(lo_cr[1-s]), .li_d(lo_d[1-s]), .start('0), .stat());
        assign {open[s], up[s], hear[s]} = {u.open, u.up, u.hear};
        assign runs[s] = u.wrun & u.u_run.meta & u.s1 & u.s2 & u.li_rst_n & u.u_rst.u_ff.meta & rst_no[s] & u_rst.u_ff.meta;       // the ring has started, no reset is left
        assign {ring_v[s], ring_c[s], rp[s], wp[s]} = {u.ring_v, u.ring_c, u.rp, u.wp};
        assign cred[s] = NW'(u.cred);
        assign n[s]    = NW'(u.n);
        assign owed[s] = NW'(u.u_tx.owed);
    end

    // ---- the reset: low for four cycles, then each side when it likes, up to LATEST
    logic [6:0] age;
    initial age = '0;
    always_ff @(posedge clk) if (age != '1) age <= age + 1'b1;
    logic [1:0] rq;
    always_ff @(posedge clk) rq <= rst_ni;
    if (STEADY) begin : g_steady
        always @(posedge clk) r_steady: assume (rst_ni == '1 && runs == '1 && open == '1 && up == '1 && hear == '1);
    end else begin : g_start
        always @(posedge clk) r_reset: assume (age >= 7'd4 || rst_ni == '0);
        always @(posedge clk) r_stays: assume (age == '0 || (rq & ~rst_ni) == '0);
        always @(posedge clk) r_latest: assume (age < 7'(LATEST) || rst_ni == '1);
    end
    wire on = STEADY || age >= 7'd4;

    // ---- what is under way to side s: words written into its ring and not read yet, and the same for credits; and the one on the wire
    logic [1:0][NW-1:0] fly_v, fly_c;
    always_comb for (int s = 0; s < 2; s++) begin
        fly_v[s] = NW'(lo_v[1-s]);
        fly_c[s] = NW'(lo_cr[1-s]);
        for (int k = 0; k < AHEAD; k++) for (int i = 0; i < RING; i++) if (rp[s][i]) begin
            fly_v[s] += NW'(ring_v[s][(i + k) % RING]);
            fly_c[s] += NW'(ring_c[s][(i + k) % RING]);
        end
    end
    // ---- where the credits of side s are: with the other side, on words that are under way, on words that wait, on their way back, not given out yet
    for (genvar s = 0; s < 2; s++) begin : g_a
        wire both = open[s] & up[1-s];
        wire [NW-1:0] sum = cred[1-s] + fly_v[s] + n[s] + owed[s] + fly_c[1-s];
        always @(posedge clk) a_sum:   assert (!on || !both || sum == NW'(DEPTH));
        always @(posedge clk) a_place: assert (!on || !(a_valid[s] && n[s] >= NW'(DEPTH)));
        always @(posedge clk) a_cred:  assert (!on || cred[s] <= NW'(DEPTH));
        always @(posedge clk) a_early: assert (!on || !lo_v[1-s] || open[s]);                                                   // no word before its place has been given out
        always @(posedge clk) a_valid_n: assert (!on || !rst_no[s] || r_valid[s] == (n[s] != '0));
        always @(posedge clk) h_ring:  assert (!on || !runs[s] || (rp[s] != '0 && (rp[s] & (rp[s] - 1'b1)) == '0 && wp[s] == {rp[s][RING-AHEAD-1:0], rp[s][RING-1:RING-AHEAD]}));
        always @(posedge clk) c_full:  cover (on && both && n[s] == NW'(DEPTH));
        always @(posedge clk) c_none:  cover (on && both && cred[s] == '0 && n[1-s] == '0 && owed[1-s] == '0);
    end
    // ---- both sides are up in time, and stay up
    logic [6:0] since;
    logic       was;
    always_ff @(posedge clk) begin
        since <= rst_ni != '1 ? '0 : since != '1 ? since + 1'b1 : since;
        was   <= on && open == '1 && up == '1 && rst_ni == '1 && rst_no == '1;
    end
    always @(posedge clk) a_up:    assert (STEADY || !on || since < 7'(WITHIN) || (open == '1 && up == '1 && hear == '1 && runs == '1));
    always @(posedge clk) a_stays: assert (!on || !was || rst_ni != '1 || rst_no != '1 || (open == '1 && up == '1));
endmodule
`default_nettype wire
