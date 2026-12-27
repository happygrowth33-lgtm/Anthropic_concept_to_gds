// ss_port: one side of a link between two tiles that touch, both ways. The two clocks have the same source, so the same frequency, but any phase,
// and the phase may move by 1,760 ps at 1 GHz while words flow (soc.md, sections 5.1 and 15).
//
// Way of a word. The sender registers every wire and sends its own clock inverted, so that it rises in the middle of the data. The receiver writes the
// word with this clock straight into its input queue. Only the valid bit and the credit of the other direction go through a ring of RING entries, one
// entry per cycle, valid or not: that is the crossing. Reading of the ring starts once, three registers after the first write was seen, and from
// then on runs along: nothing is synchronised again, so nothing can go wrong again as long as the phase stays within the ring.
//
//   A: lo_d, lo_v at 0        B: queue and ring written at 0.5 (its li_clk)        ring read 3 to 4 cycles later: a_valid, a_h        next cycle: r_d
//
// Credits: one per place of the queue. A credit counts in the cycle in which it is read from the ring. Start of the link: link_hello.sv.
// 12 places give a word per cycle at every phase and with up to 1.2 ns of wire each way; 10 places only without wires.
// The ring starts at the rising edge of the hello pulse, so entry i always belongs to cycle i (modulo RING) of the sender.
//
// The start can be forced: stat[2:0] shows how the reading pointer stands against the own cycles; the same number given to `start` before the reset
// ends puts it there again, whatever the first synchroniser saw. The write pointer is watched through synchronisers all the time (it changes one bit
// at a time): stat[5:3] is its distance, 2 at the start. One step away is normal. Two steps mean that the phase has moved by more than a cycle:
// stat[7] stays up, at least 760 ps before the first word can be lost.
//
// rst_n has to be released in step with clk while clk runs: a soc_rst stands in front of every port (mesh_node has one). If the clock starts after the
// reset has ended, the ring starts at a wrong place.
`default_nettype none
module ss_port #(
    parameter int W      = 132,                 // bits of a word, header on top
    parameter int HW     = 68,                  // its top bits that are shown when the word arrives, so that its way is known when it can be read
    parameter int DEPTH  = 12,                  // input queue; a credit is back after 10 cycles, 11 or 12 with 1 ns of wire each way (docs/design/mesh.md)
    parameter int OQ     = 4,                   // output queue with the register that drives the wires
    parameter int RING   = 6,                   // even
    parameter int SLICE  = 128,                 // bits of a slice of the data path
    parameter int AGE_PS = 1240                 // simulation: what is read must have been written this long ago (1,200 ps of way, 40 of a register)
) (
    input  wire             clk,
    input  wire             rst_n,              // released in step with clk, which has to run
    // to the neighbour
    input  wire             t_valid,
    output wire             t_ready,
    input  wire  [W-1:0]    t_d,
    // from the neighbour
    output wire             a_valid,            // a word arrives: it can be read from the next cycle on
    output wire  [HW-1:0]   a_h,
    output logic            r_valid,            // head of the queue
    input  wire             r_pop,
    output wire  [W-1:0]    r_d,
    // wires
    output wire             lo_clk,
    output wire             lo_v,
    output wire             lo_cr,
    output wire  [W-1:0]    lo_d,
    input  wire             li_clk,
    input  wire             li_v,
    input  wire             li_cr,
    input  wire  [W-1:0]    li_d,
    // start of the ring
    input  wire  [2:0]      start,              // 0: by itself; 1 to RING: forced
    output wire  [7:0]      stat                // [2:0] start value in use, 0 before; [5:3] distance of the pointers; [6] link is up; [7] phase has moved too far
);
    localparam int HALF = RING / 2;
    localparam int NW = $clog2(DEPTH + 1);
    localparam int D = W - HW;                  // the header has a slice of its own, because it is read twice

    // ---- clock of the neighbour
    wire              li_rst_n;
    soc_rst u_rst (.clk(li_clk), .rst_ni(rst_n), .rst_no(li_rst_n));
    logic             low, wrun;                // the wire has been 0; the ring runs
    logic [RING-1:0]  wp;                       // entry that the next edge writes, one hot
    logic [HALF-1:0]  wj;                       // the same as a Johnson code, for the watch
    logic [DEPTH-1:0] wq;                       // place that the next word takes, one hot
    logic [RING-1:0]  ring_v, ring_c;
    wire              wgo = wrun | (low & li_cr);
    always_ff @(posedge li_clk or negedge li_rst_n)
        if (!li_rst_n) begin
            low  <= 1'b0;
            wrun <= 1'b0;
            wp   <= RING'(1);
            wj   <= '0;
            wq   <= DEPTH'(1);
        end else begin
            low  <= low | !li_cr;
            wrun <= wgo;
            if (wgo)  wp <= {wp[RING-2:0], wp[RING-1]};
            if (wgo)  wj <= {wj[HALF-2:0], !wj[HALF-1]};
            if (li_v) wq <= {wq[DEPTH-2:0], wq[DEPTH-1]};
        end
    for (genvar i = 0; i < RING; i++) begin : g_ring
        always_ff @(posedge li_clk) if (wp[i]) {ring_v[i], ring_c[i]} <= {li_v, li_cr};
    end

    // ---- own clock: start of the ring
    wire              s1;
    logic             s2, s3;
    logic [RING-1:0]  cy, rp;                   // own cycle; entry that is read, both one hot
    logic [RING-1:0]  rp_f;                     // where a forced start wants it in the next cycle
    logic [3:0]       lap;                      // the first RING entries may be old when the start is forced: nobody listens before
    wire              hear = lap[3];
    soc_sync_ff u_run (.clk, .rst_n, .d(wrun), .q(s1));
    always_comb begin
        rp_f = '0;
        for (int f = 1; f <= RING; f++)
            for (int i = 0; i < RING; i++) rp_f[i] |= start == 3'(f) && cy[(i + f + RING - 2) % RING];
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            s2  <= 1'b0;
            s3  <= 1'b0;
            rp  <= RING'(1);
            lap <= '0;
        end else begin
            s2 <= s1;
            s3 <= s2;
            rp <= start != '0 ? rp_f : s2 ? {rp[RING-2:0], rp[RING-1]} : rp;
            if (s2 && !hear) lap <= lap + 1'b1;
            // Forced start: s2 may rise a cycle earlier or later than in the run that is repeated. So lap begins half a round after that place, with the
            // number that it has there in the free run.
            if (start != '0 && lap == '0) lap <= s2 && rp[RING/2] ? 4'(RING/2 + 1) : '0;
        end
    wire v_c = |(ring_v & rp);
    wire c_c = |(ring_c & rp);

    // ---- words that arrive
    logic [DEPTH-1:0] wa, ra;                   // place of the word that arrives, of the head; one hot
    logic [NW-1:0]    n;
    wire              open;                     // our credits are out: before that a valid bit means nothing
    assign a_valid = open & v_c;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wa      <= DEPTH'(1);
            ra      <= DEPTH'(1);
            n       <= '0;
            r_valid <= 1'b0;
        end else begin
            if (a_valid) wa <= {wa[DEPTH-2:0], wa[DEPTH-1]};
            if (r_pop)   ra <= {ra[DEPTH-2:0], ra[DEPTH-1]};
            n       <= n + NW'(a_valid) - NW'(r_pop);
            r_valid <= a_valid | (n > NW'(1)) | (r_valid & !r_pop);
        end

    // ---- credits, both ways
    wire  heard, up, first, cr;
    logic [NW-1:0] cred;
    wire  use_cr;
    hello_tx #(.PER(RING), .DEPTH(DEPTH)) u_tx (.clk, .rst_n, .cy, .hear, .heard, .open, .give(r_pop), .cr_o(lo_cr));
    hello_rx #(.PER(RING)) u_rx (.clk, .rst_n, .en(hear), .c(c_c), .heard, .up, .first, .cr);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)     cred <= '0;
        else if (first) cred <= NW'(HALF + 1);
        else            cred <= cred + NW'(cr) - NW'(use_cr);

    // ---- data path
    wire [OQ-1:0] load, shift;
    link_send #(.OQ(OQ)) u_send (.clk, .rst_n, .t_valid, .t_ready, .may(cr | (cred != '0)), .use_cr, .lo_v, .load, .shift);
    link_clk u_clk (.clk, .rst_n, .lo_clk);
    wire [DEPTH-1:0] we = {DEPTH{li_v}} & wq;
    link_in  #(.B(HW), .DEPTH(DEPTH), .LOOK(1'b1)) u_hi (.li_clk, .we, .li_d(li_d[D +: HW]), .rsel(ra), .r_d(r_d[D +: HW]), .asel(wa), .a_d(a_h));
    link_out #(.B(HW), .OQ(OQ)) u_ho (.clk, .load, .shift, .t_d(t_d[D +: HW]), .lo_d(lo_d[D +: HW]));
    for (genvar i = 0; i < D; i += SLICE) begin : g_s
        localparam int B = D - i < SLICE ? D - i : SLICE;
        link_in  #(.B(B), .DEPTH(DEPTH)) u_i (.li_clk, .we, .li_d(li_d[i +: B]), .rsel(ra), .r_d(r_d[i +: B]), .asel('0), .a_d());
        link_out #(.B(B), .OQ(OQ)) u_o (.clk, .load, .shift, .t_d(t_d[i +: B]), .lo_d(lo_d[i +: B]));
    end

    // ---- what the ring looks like from here
    logic [HALF-1:0] wj_s;
    logic [2:0]      ix_w, ix_r, ix_c, ix_w_q, ix_r_q, gap, used;
    logic            warn, seen;
    for (genvar i = 0; i < HALF; i++) begin : g_wj
        soc_sync_ff u (.clk, .rst_n, .d(wj[i]), .q(wj_s[i]));
    end
    always_comb begin
        ix_w = '0;                              // Johnson code: as many ones as steps, then as many zeros
        for (int i = 0; i < HALF; i++) ix_w += 3'(wj_s[i] ^ wj_s[HALF-1]);
        if (wj_s[HALF-1]) ix_w += 3'(HALF);
        ix_r = '0;
        ix_c = '0;
        for (int i = 0; i < RING; i++) begin
            if (rp[i]) ix_r |= 3'(i);
            if (cy[i]) ix_c |= 3'(i);
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ix_w_q <= '0;
            ix_r_q <= '0;
            gap   <= '0;
            used   <= '0;
            seen   <= 1'b0;
            warn   <= 1'b0;
        end else begin
            ix_w_q <= ix_w;
            ix_r_q <= ix_r;
            gap   <= ix_w_q >= ix_r_q ? ix_w_q - ix_r_q : ix_w_q + 3'(RING) - ix_r_q;
            if (s3 && rp[0]) used <= ix_c + 1'b1;
            seen   <= hear;
            if (seen && (gap == '0 || gap > 3'd3)) warn <= 1'b1;
        end
    assign stat = {warn, up, gap, used};

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_place:  assert property (@(posedge clk) disable iff (!rst_n) a_valid |-> n < NW'(DEPTH)) else $error("ss_port: input queue overflows");
    a_pop:    assert property (@(posedge clk) disable iff (!rst_n) r_pop |-> r_valid) else $error("ss_port: pop without a word");
    a_credit: assert property (@(posedge clk) disable iff (!rst_n) cr && !use_cr |-> cred < NW'(DEPTH)) else $error("ss_port: more credits than places");
    a_send:   assert property (@(posedge clk) disable iff (!rst_n) use_cr |-> cr || cred != '0) else $error("ss_port: word without a credit");
    /* verilator lint_on SYNCASYNCNET */
    // Age of what is read. Without delays in the simulation this is the only place where a phase that has moved too far shows as it would in a chip.
    ss_age #(.DEPTH(DEPTH), .RING(RING), .AGE_PS(AGE_PS)) u_age (.li_clk, .wp, .we, .clk, .on(hear & rst_n), .rp, .r_valid, .ra);
`endif
endmodule

`ifndef SYNTHESIS
// ss_age: simulation only. A simulation without delays reads a word that was written a moment ago; a chip needs the time from the queue to the first
// register behind it. So everything that is read has to be AGE_PS old.
module ss_age #(
    parameter int DEPTH  = 10,
    parameter int RING   = 6,
    parameter int AGE_PS = 1240
) (
    input  wire               li_clk,
    input  wire  [RING-1:0]   wp,
    input  wire  [DEPTH-1:0]  we,
    input  wire               clk,
    input  wire               on,
    input  wire  [RING-1:0]   rp,
    input  wire               r_valid,
    input  wire  [DEPTH-1:0]  ra
);
    realtime t_ring [RING];
    realtime t_q [DEPTH];
    always @(posedge li_clk) begin
        for (int i = 0; i < RING; i++)  if (wp[i]) t_ring[i] <= $realtime;
        for (int i = 0; i < DEPTH; i++) if (we[i]) t_q[i]    <= $realtime;
    end
    always @(posedge clk) if (on) begin
        for (int i = 0; i < RING; i++)
            if (rp[i]) a_ring: assert (($realtime - t_ring[i]) / 1ps >= AGE_PS)
                else $error("ss_port: ring entry read %0.0f ps after its write", ($realtime - t_ring[i]) / 1ps);
        for (int i = 0; i < DEPTH; i++)
            if (r_valid && ra[i]) a_word: assert (($realtime - t_q[i]) / 1ps >= AGE_PS)
                else $error("ss_port: word read %0.0f ps after its write", ($realtime - t_q[i]) / 1ps);
    end
endmodule
`endif
`default_nettype wire
