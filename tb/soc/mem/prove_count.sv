// The crossing of the near link, mem_link_count, with two clocks that have nothing to do with each other: prove.py count.
//
// A step of the model is any moment: in each one either clock may rise, both, or none, and either reset may end. The first register behind the crossing may see a
// pointer that changes at its edge as it was before or as it is after, each bit by itself (soc_sync_ff below).
//   a_some   nobody hears of a thing that did not happen, and nobody hears of one twice: what was taken never passes what was put in
//   a_all    nothing gets lost: once the pointer has come through the registers, `some` stands as long as anything has not been taken
//   a_old    when `some` says so, place r has been written, and it is not written again before it is taken
// Assumed: at most 2^LG are on the way (r_place; node: a tag is used once at a time, a_tag, and at most 32 words are not reported, a_room).
`default_nettype none
module prove_count_top #(parameter int LG = 5) (input wire wclk, wrst_n, put, clk, rst_n, get);
    wire [LG-1:0] w, r;
    wire some;
    mem_link_count #(.LG(LG)) u (.*);

    // counted without an end: these never wrap within what is compared (LG + 3 bits, differences only)
    logic [LG+2:0] n_put, n_get;
    always_ff @(posedge wclk or negedge wrst_n) if (!wrst_n) n_put <= '0; else if (put) n_put <= n_put + 1'b1;
    always_ff @(posedge clk or negedge rst_n)   if (!rst_n)  n_get <= '0; else if (get) n_get <= n_get + 1'b1;
    wire [LG+2:0] open = n_put - n_get;

    function automatic logic [LG:0] bin(input logic [LG:0] g);
        logic [LG:0] b;
        b = '0;
        for (int i = 0; i <= LG; i++) b[i] = ^(g >> i);
        return b;
    endfunction
    wire [LG:0] m0, m1, m2 = bin(u.u_s.q);                              // what each of the three registers holds, as a number
    wire [LG:0] g0, g1;
    for (genvar i = 0; i <= LG; i++) begin : g_look
        assign g0[i] = u.u_s.g_bit[i].u_ff.meta;
        assign g1[i] = u.u_s.g_bit[i].u_ff.q;
    end
    assign m0 = bin(g0);
    assign m1 = bin(g1);
    // the way from the writer to the reader, cut into four pieces; each is a number of things, none of them negative
    wire [LG:0]   d0 = u.wb - m0, d1 = m0 - m1, d2 = m1 - m2, d3 = m2 - u.ab;
    wire [LG+2:0] way = (LG+3)'(d0) + (LG+3)'(d1) + (LG+3)'(d2) + (LG+3)'(d3);

    wire step;                                                          // every moment of the model (prove.py makes $ff of its registers)
    logic run = 1'b0, wq, rq;
    always_ff @(posedge step) {run, wq, rq} <= {1'b1, wrst_n, rst_n};
    always_comb begin
        r_reset: assume (run || (!wrst_n && !rst_n));
        r_once:  assume (!run || ((wrst_n || !wq) && (rst_n || !rq)));  // a reset ends once
        r_place: assume (!put || open < (LG+3)'(1 << LG));
        r_get:   assume (!get || some);
        h_wg:    assert (!run || u.wg == (u.wb ^ (u.wb >> 1)));
        h_ag:    assert (!run || u.ag == (u.ab ^ (u.ab >> 1)));
        h_cnt:   assert (!run || (u.wb == (LG+1)'(n_put) && u.ab == (LG+1)'(n_get)));
        h_way:   assert (!run || way == open);
        h_most:  assert (!run || open <= (LG+3)'(1 << LG));
        a_some:  assert (!run || !some || open != '0);
        a_all:   assert (!run || m2 != u.wb || some == (open != '0));
        a_old:   assert (!run || !some || (LG+1)'(d3) <= (LG+1)'(open) && r == LG'(n_get));
        c_full:  cover (run && open == (LG+3)'(1 << LG) && some);
    end
endmodule

// stands in for the one of soc_sync.sv, whose random choice no proof tool can read. The same rule: a bit that changes at the edge is seen now or a cycle later
module soc_sync_ff (input wire clk, rst_n, d, output logic q);
    wire step, late;                                                    // late: nothing drives it, so it may be anything at any time
    logic meta, d_q;
    always_ff @(posedge step) d_q <= d;                                 // as it stood a moment ago
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {q, meta} <= 2'b00;
        else        {q, meta} <= {meta, late ? d_q : d};
endmodule
module soc_sync3 #(parameter int W = 1) (input wire clk, rst_n, input wire [W-1:0] d, output logic [W-1:0] q);
    wire [W-1:0] s;
    for (genvar i = 0; i < W; i++) begin : g_bit
        soc_sync_ff u_ff (.clk, .rst_n, .d(d[i]), .q(s[i]));
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) q <= '0;
        else        q <= s;
endmodule
`default_nettype wire
