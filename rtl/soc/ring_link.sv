// ring_link: the way of a channel's 256-byte words between the end of its strip and the HBM port, up to 16.8 mm (docs/design/soc.md, 6.2).
//
//   strip end (clk_e)                                                                               HBM end (clk_m)
//   hw -> beat_pack --+-> gray_port ==> stations ==> gray_port --+-> beat_unpack -------------------> hw
//   hr -> count ------+                                          +-> reads, each with its number ----> hr
//   hd <- beat_unpack <-- gray_port <== stations <== gray_port <--+-- beat_pack <- 64 words of hd <--- hd
//   hw_done <-----------------------------------------------------+-- writes that HBM has taken
//
// 7 words travel in 8 beats. The two ends keep what port R of hbm_ctrl promises: a read returns every write that was taken before it or in the same cycle. A read
// carries the number of the last write that it has to see, and is offered to the memory only when that write has been taken there; it may well overtake
// the last beat of this word on the link. Writes that come after a read may pass it, as they may in hbm_ctrl.
//
// Numbers count modulo 128. That is enough because at most 63 writes are between the two ends, and because writes wait once PASS of them have gone by the oldest read.
`default_nettype none

// ring_link_e: the end at the strip.
module ring_link_e #(
    parameter int LGD   = 6,                    // words of the queue at each end: 12 and 2 for every cycle of way keep a word per cycle
    parameter int A_W   = 25,
    localparam int BW   = 1792,
    localparam int W    = BW + 2 + A_W + 1 + A_W + 7
) (
    input  wire                 clk,
    input  wire                 rst_n,          // from a soc_rst, as for gray_port
    input  wire                 hw_valid,
    output logic                hw_ready,
    input  wire  [A_W-1:0]      hw_addr,
    input  wire  [2047:0]       hw_data,
    input  wire                 hr_valid,
    output logic                hr_ready,
    input  wire  [A_W-1:0]      hr_addr,
    output logic                hd_valid,       // cannot be stopped
    output logic [2047:0]       hd_data,
    output logic                hw_done,        // pulse: HBM has taken one more write
    output logic                up,             // the link has been set up
    output wire                 lo_clk, lo_v, lo_cr,
    output wire  [W-1:0]        lo_d,
    input  wire                 li_clk, li_v, li_cr,
    input  wire  [W-1:0]        li_d
);
    logic              t_valid, t_ready, r_valid;
    logic [W-1:0]      t_d, r_d;
    logic [7:0]        stat;
    // writes: at most 63 between the ends
    logic [5:0]        open;
    logic [6:0]        num, num_n;              // number of the last write that was taken
    logic              p_rdy, w_take, b_v, b_first, more;
    logic [BW-1:0]     b_d;
    logic [A_W-1:0]    b_a;
    assign hw_ready = p_rdy && more;
    assign w_take   = hw_valid && hw_ready;
    assign num_n    = num + 7'(w_take);
    beat_pack #(.W(2048), .SB(A_W)) u_pack (.clk, .rst_n, .i_valid(hw_valid && more), .i_ready(p_rdy), .i_d(hw_data), .i_s(hw_addr), .o_valid(b_v), .o_ready(t_ready), .o_first(b_first), .o_d(b_d), .o_s(b_a));
    // reads: a register, so that nothing of the strip hangs on the queue of the link
    logic              a_v;
    logic [A_W+6:0]    a_d;
    assign hr_ready = !a_v || t_ready;
    assign t_valid  = b_v || a_v;
    assign t_d      = {b_v, b_first, b_a, a_v, a_d, b_d};
    // what comes back
    logic              d_v, d_first;
    logic [2:0]        d_n;                     // writes that HBM has taken
    logic [6:0]        told;                    // of them: not yet given on
    assign {d_v, d_first, d_n} = {r_valid && r_d[BW], r_d[BW+1], r_valid ? r_d[BW+2 +: 3] : 3'd0};
    beat_unpack #(.W(2048), .SB(1)) u_unpack (.clk, .rst_n, .i_valid(d_v), .i_first(d_first), .i_d(r_d[BW-1:0]), .i_s(1'b0), .o_valid(hd_valid), .o_d(hd_data), .o_s());
    assign hw_done = told != '0;
    assign up      = stat[6];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {open, num, told} <= '0;
            more <= 1'b0;
            a_v  <= 1'b0;
        end else begin
            num  <= num_n;
            told <= told + 7'(d_n) - 7'(hw_done);
            open <= open + 6'(w_take) - 6'(hw_done);
            more <= open + 6'(w_take) < 6'd62 + 6'(hw_done);        // after this cycle at least one may come
            if (hr_ready) a_v <= hr_valid;
        end
    always_ff @(posedge clk) if (hr_ready) a_d <= {num_n, hr_addr};
    gray_port #(.W(W), .HW(1), .LGD(LGD)) u_port (.clk, .rst_n, .t_valid, .t_ready, .t_d, .a_valid(), .a_h(), .r_valid, .r_pop(r_valid), .r_d, .lo_clk, .lo_v, .lo_cr, .lo_d, .li_clk, .li_v, .li_cr, .li_d, .stat);
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_open: assert property (@(posedge clk) disable iff (!rst_n) !(hw_done && open == '0)) else $error("ring_link: more writes stored than taken");
    a_most: assert property (@(posedge clk) disable iff (!rst_n) !(w_take && open == '1));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

// ring_link_m: the end at the HBM port.
module ring_link_m #(
    parameter int LGD   = 6,
    parameter int A_W   = 25,
    parameter int RQ_LG = 4,                    // log2 of the reads that wait here; more than the three words by which the end of a write may come after its read
    parameter int HD_LG = 6,                    // log2 of the words of hd that find a place here
    parameter int PASS  = 48,                   // writes that may pass a read
    localparam int BW   = 1792,
    localparam int W    = BW + 2 + A_W + 1 + A_W + 7
) (
    input  wire                 clk,
    input  wire                 rst_n,
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [A_W-1:0]      hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [A_W-1:0]      hr_addr,
    input  wire                 hd_valid,       // cannot be stopped, nor has it to be: see room
    input  wire  [2047:0]       hd_data,
    output logic                up,
    output wire                 lo_clk, lo_v, lo_cr,
    output wire  [W-1:0]        lo_d,
    input  wire                 li_clk, li_v, li_cr,
    input  wire  [W-1:0]        li_d
);
    logic              t_valid, t_ready, r_valid, r_pop;
    logic [W-1:0]      t_d, r_d;
    logic [7:0]        stat;
    assign up = stat[6];
    // ---- words that come in: a beat is taken when the word that stands at the port goes in this cycle or is gone
    logic              i_bv, i_first, i_av, u_v, w_v, w_go, stop, a_rdy;
    logic [A_W-1:0]    i_wa, i_ra;
    logic [6:0]        i_n;
    assign {i_bv, i_first, i_wa, i_av, i_n, i_ra} = r_d[W-1:BW];
    assign hw_valid = (u_v || w_v) && !stop;
    assign w_go     = hw_valid && hw_ready;
    assign r_pop    = r_valid && (!i_bv || w_go || !(u_v || w_v)) && (!i_av || a_rdy);
    beat_unpack #(.W(2048), .SB(A_W)) u_unpack (.clk, .rst_n, .i_valid(r_pop && i_bv), .i_first, .i_d(r_d[BW-1:0]), .i_s(i_wa), .o_valid(u_v), .o_d(hw_data), .o_s(hw_addr));
    // ---- reads
    logic              a_v, a_pop;
    logic [6:0]        a_n, num;                // the write that the read has to see; the last one that HBM has taken
    logic [6:0]        lead;                    // how many it has taken after that one; negative: some are missing
    logic [A_W-1:0]    a_a;
    eng_fifo #(.W(7 + A_W), .LG(RQ_LG)) u_rq (.clk, .rst_n, .i_valid(r_pop && i_av), .i_ready(a_rdy), .i_data({i_n, i_ra}), .o_valid(a_v), .o_ready(a_pop), .o_data({a_n, a_a}));
    assign lead  = num - a_n;
    // ---- places for hd: a read is asked for when the buffer cannot overflow, not only when a place is free for each one: that would allow 64 under way, too few
    // for the way through the memory. The link takes seven words in eight cycles, at the worst six in seven more slowly (its other clock), so n words that come one
    // after another fill n / 4 places at most.
    logic [HD_LG:0]    n;                       // words here, with the one at the output of the RAM
    logic [9:0]        way;                     // reads offered to HBM whose word has not come
    logic              room, q_v, q_rdy, re;
    logic [HD_LG-1:0]  wa, ra;
    logic [2047:0]     q_d;
    assign a_pop = a_v && !lead[6] && room && (!hr_valid || hr_ready);
    npu_ramfifo #(.LG(HD_LG)) u_hq (.clk, .rst_n, .put(hd_valid), .waddr(wa), .re, .raddr(ra), .valid(q_v), .ready(q_rdy));
    ram_1r1w #(.AW(HD_LG), .DW(2048)) u_ram (.clk, .we(hd_valid), .waddr(wa), .wdata(hd_data), .re, .raddr(ra), .rdata(q_d));
    // ---- back to the strip: beats, and how many writes HBM has taken
    logic              b_v, b_first;
    logic [BW-1:0]     b_d;
    logic [6:0]        done;                    // not told yet
    logic [2:0]        tell;
    beat_pack #(.W(2048), .SB(1)) u_pack (.clk, .rst_n, .i_valid(q_v), .i_ready(q_rdy), .i_d(q_d), .i_s(1'b0), .o_valid(b_v), .o_ready(t_ready), .o_first(b_first), .o_d(b_d), .o_s());
    assign tell    = done > 7'd7 ? 3'd7 : done[2:0];
    assign t_valid = b_v || done != '0;
    assign t_d     = W'({tell, b_first, b_v, b_d});
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {w_v, hr_valid, stop, room} <= '0;
            {num, n, way, done}         <= '0;
        end else begin
            w_v      <= (u_v || w_v) && !w_go;
            num      <= num + 7'(w_go);
            stop     <= a_v && !a_pop && !lead[6] && lead >= 7'(PASS);
            if (!hr_valid || hr_ready) hr_valid <= a_pop;
            n        <= n + (HD_LG+1)'(hd_valid) - (HD_LG+1)'(q_v && q_rdy);
            way      <= way + 10'(a_pop) - 10'(hd_valid);
            room     <= {n, 2'b00} + (HD_LG+3)'(way) < (HD_LG+3)'(4 * (2**HD_LG - 6));
            done     <= done + 7'(w_go) - (t_ready ? 7'(tell) : 7'd0);
        end
    always_ff @(posedge clk) if (!hr_valid || hr_ready) hr_addr <= a_a;
    gray_port #(.W(W), .HW(1), .LGD(LGD)) u_port (.clk, .rst_n, .t_valid, .t_ready, .t_d, .a_valid(), .a_h(), .r_valid, .r_pop, .r_d, .lo_clk, .lo_v, .lo_cr, .lo_d, .li_clk, .li_v, .li_cr, .li_d, .stat);
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_hw:   assert property (@(posedge clk) disable iff (!rst_n) hw_valid && !hw_ready |=> hw_valid && $stable({hw_addr, hw_data})) else $error("ring_link: a write changes while it waits");
    a_hr:   assert property (@(posedge clk) disable iff (!rst_n) hr_valid && !hr_ready |=> hr_valid && $stable(hr_addr)) else $error("ring_link: a read changes while it waits");
    a_hd:   assert property (@(posedge clk) disable iff (!rst_n) hd_valid |-> n < (HD_LG+1)'(2**HD_LG) && way != '0) else $error("ring_link: no place for a word of HBM, or nobody asked for it");
    a_lead: assert property (@(posedge clk) disable iff (!rst_n) a_v && !lead[6] |-> lead < 7'd60);
    a_rq:   assert property (@(posedge clk) disable iff (!rst_n) !(way == '1 && a_pop));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

// ring_link: both ends and the registers between them, for benches.
module ring_link #(
    parameter int NST   = 21,                   // stations on each way
    parameter int LGD   = 6,
    parameter int A_W   = 25
) (
    input  wire                 clk_e,
    input  wire                 rst_e_n,        // from anywhere
    input  wire                 e_hw_valid,
    output wire                 e_hw_ready,
    input  wire  [A_W-1:0]      e_hw_addr,
    input  wire  [2047:0]       e_hw_data,
    input  wire                 e_hr_valid,
    output wire                 e_hr_ready,
    input  wire  [A_W-1:0]      e_hr_addr,
    output wire                 e_hd_valid,
    output wire  [2047:0]       e_hd_data,
    output wire                 e_hw_done,
    output wire                 up_e,
    input  wire                 clk_m,
    input  wire                 rst_m_n,
    output wire                 m_hw_valid,
    input  wire                 m_hw_ready,
    output wire  [A_W-1:0]      m_hw_addr,
    output wire  [2047:0]       m_hw_data,
    output wire                 m_hr_valid,
    input  wire                 m_hr_ready,
    output wire  [A_W-1:0]      m_hr_addr,
    input  wire                 m_hd_valid,
    input  wire  [2047:0]       m_hd_data,
    output wire                 up_m
);
    localparam int W = 1792 + 2 + A_W + 1 + A_W + 7;
    wire               re_n, rm_n;
    wire [NST:0]       u_clk, u_v, u_cr, d_clk, d_v, d_cr;                 // [0] at the strip
    wire [NST:0][W-1:0] u_d, d_d;
    soc_rst u_re (.clk(clk_e), .rst_ni(rst_e_n), .rst_no(re_n));
    soc_rst u_rm (.clk(clk_m), .rst_ni(rst_m_n), .rst_no(rm_n));
    ring_link_e #(.LGD(LGD), .A_W(A_W)) u_e (.clk(clk_e), .rst_n(re_n), .hw_valid(e_hw_valid), .hw_ready(e_hw_ready), .hw_addr(e_hw_addr), .hw_data(e_hw_data), .hr_valid(e_hr_valid), .hr_ready(e_hr_ready), .hr_addr(e_hr_addr),
        .hd_valid(e_hd_valid), .hd_data(e_hd_data), .hw_done(e_hw_done), .up(up_e), .lo_clk(u_clk[0]), .lo_v(u_v[0]), .lo_cr(u_cr[0]), .lo_d(u_d[0]), .li_clk(d_clk[0]), .li_v(d_v[0]), .li_cr(d_cr[0]), .li_d(d_d[0]));
    ring_link_m #(.LGD(LGD), .A_W(A_W)) u_m (.clk(clk_m), .rst_n(rm_n), .hw_valid(m_hw_valid), .hw_ready(m_hw_ready), .hw_addr(m_hw_addr), .hw_data(m_hw_data), .hr_valid(m_hr_valid), .hr_ready(m_hr_ready), .hr_addr(m_hr_addr),
        .hd_valid(m_hd_valid), .hd_data(m_hd_data), .up(up_m), .lo_clk(d_clk[NST]), .lo_v(d_v[NST]), .lo_cr(d_cr[NST]), .lo_d(d_d[NST]), .li_clk(u_clk[NST]), .li_v(u_v[NST]), .li_cr(u_cr[NST]), .li_d(u_d[NST]));
    for (genvar i = 0; i < NST; i++) begin : st
        link_rep #(.W(W)) u_up (.rst_ni(rst_e_n), .ci_clk(u_clk[i]), .ci_v(u_v[i]), .ci_cr(u_cr[i]), .ci_d(u_d[i]), .co_clk(u_clk[i+1]), .co_v(u_v[i+1]), .co_cr(u_cr[i+1]), .co_d(u_d[i+1]));
        link_rep #(.W(W)) u_dn (.rst_ni(rst_m_n), .ci_clk(d_clk[i+1]), .ci_v(d_v[i+1]), .ci_cr(d_cr[i+1]), .ci_d(d_d[i+1]), .co_clk(d_clk[i]), .co_v(d_v[i]), .co_cr(d_cr[i]), .co_d(d_d[i]));
    end
endmodule

// chan_fence: a copy is over only when all its words are in HBM (soc.md, decision D5). The DMA answers when the port beside it has taken its last word; behind that port is
// a ring link. So an answer waits here until every write that was taken before it has been stored. In front of all who hear the DMA.
module chan_fence #(
    parameter int LG = 3                        // log2 of the answers that may wait: at least the commands that the DMA holds
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 w_take,         // the link takes a write
    input  wire                 w_done,         // HBM has taken one
    input  wire                 i_valid,        // answer of the DMA: pulses
    input  wire  [7:0]          i_tag,
    input  wire  [3:0]          i_err,
    output logic                o_valid,
    output logic [7:0]          o_tag,
    output logic [3:0]          o_err
);
    logic [6:0]        a, z;                    // numbers of the last write taken, of the last one stored
    logic              v, rdy, ok;
    logic [6:0]        n;
    logic [7:0]        tag;
    logic [3:0]        err;
    logic [6:0]        d;
    eng_fifo #(.W(19), .LG(LG)) u_q (.clk, .rst_n, .i_valid, .i_ready(rdy), .i_data({a + 7'(w_take), i_tag, i_err}), .o_valid(v), .o_ready(ok), .o_data({n, tag, err}));
    assign d  = z - n;                          // at most 63 are on the way, and an answer leaves as soon as it can
    assign ok = v && !d[6];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {a, z}  <= '0;
            o_valid <= 1'b0;
        end else begin
            a       <= a + 7'(w_take);
            z       <= z + 7'(w_done);
            o_valid <= ok;
        end
    always_ff @(posedge clk) {o_tag, o_err} <= {tag, err};
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_room: assert property (@(posedge clk) disable iff (!rst_n) i_valid |-> rdy) else $error("chan_fence: more answers than places");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
