// gray_port: one side of a long link, or of a link between two clocks that have nothing to do with each other. Same ports as ss_port.
//
// The words come with the clock of the sender, through any number of registers on the way (link_rep), into a queue of 2^LGD words. The number of
// words written goes to the reader as a Gray pointer through three registers, the number of credits received to the sender in the same way: only
// numbers that change one bit at a time ever meet another clock. The queue has to hold what can be under way: about 12 words and 2 for every cycle
// of wire one way give a word per cycle. Hello at the start as in ss_port (link_hello.sv).
`default_nettype none
module gray_port #(
    parameter int W     = 132,                  // bits of a word, header on top
    parameter int HW    = 68,                   // its top bits that are shown when the word arrives
    parameter int LGD   = 4,                    // queue of 2^LGD words
    parameter int OQ    = 4,
    parameter int SLICE = 128
) (
    input  wire             clk,
    input  wire             rst_n,              // released in step with clk, which has to run: from a soc_rst
    // to the other side
    input  wire             t_valid,
    output wire             t_ready,
    input  wire  [W-1:0]    t_d,
    // from the other side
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
    output wire  [7:0]      stat                // [6] link is up, as in ss_port
);
    localparam int DEPTH = 1 << LGD;
    localparam int PER   = 6;                   // of the hello pulses; the same number as the ring of ss_port
    localparam int D     = W - HW;
    localparam int BW    = $clog2(PER/2 + 2);
    function automatic logic [LGD:0] gray(input logic [LGD:0] b);
        return b ^ (b >> 1);
    endfunction

    // ---- clock that came with the words
    wire              li_rst_n;
    soc_rst u_rst (.clk(li_clk), .rst_ni(rst_n), .rst_no(li_rst_n));
    logic             alive, cr_q;
    logic [DEPTH-1:0] wq;                       // place of the next word, one hot
    logic [LGD:0]     wb, wg;                   // words written: binary, Gray
    logic [LGD:0]     cb, cg;                   // credits received
    logic [BW-1:0]    late;                     // credits of the first row that are not counted yet: the pointer goes one step at a time
    wire              heard, up, first, cr;
    wire  [LGD:0]     wb_n = wb + 1'b1, cb_n = cb + 1'b1;
    hello_rx #(.PER(PER)) u_rx (.clk(li_clk), .rst_n(li_rst_n), .en(alive), .c(cr_q), .heard, .up, .first, .cr);
    always_ff @(posedge li_clk or negedge li_rst_n)
        if (!li_rst_n) begin
            alive <= 1'b0;
            cr_q  <= 1'b0;
            wq    <= DEPTH'(1);
            {wb, wg, cb, cg} <= '0;
            late  <= '0;
        end else begin
            alive <= 1'b1;
            cr_q  <= li_cr;
            if (li_v) begin
                wq <= {wq[DEPTH-2:0], wq[DEPTH-1]};
                wb <= wb_n;
                wg <= gray(wb_n);
            end
            if (first)                     late <= BW'(PER/2 + 1);
            else if (late != '0 && !cr)    late <= late - 1'b1;
            if (cr || late != '0) begin
                cb <= cb_n;
                cg <= gray(cb_n);
            end
        end

    // ---- crossing: three registers for every bit
    wire              hear, heard_s, up_s;
    wire  [LGD:0]     wg_s, cg_s;
    soc_sync3 #(.W(3)) u_s0 (.clk, .rst_n, .d({alive, heard, up}), .q({hear, heard_s, up_s}));
    soc_sync3 #(.W(LGD+1)) u_s1 (.clk, .rst_n, .d(wg), .q(wg_s));
    soc_sync3 #(.W(LGD+1)) u_s2 (.clk, .rst_n, .d(cg), .q(cg_s));

    // ---- own clock: words that arrive
    logic [DEPTH-1:0] wa, ra;
    logic [LGD:0]     ab, ag, n, sb, sg;        // words that have arrived; words in the queue; words sent
    wire  [LGD:0]     ab_n = ab + 1'b1, sb_n = sb + 1'b1;
    wire              use_cr;
    assign a_valid = wg_s != ag;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wa      <= DEPTH'(1);
            ra      <= DEPTH'(1);
            {ab, ag, n, sb, sg} <= '0;
            r_valid <= 1'b0;
        end else begin
            if (a_valid) begin
                wa <= {wa[DEPTH-2:0], wa[DEPTH-1]};
                ab <= ab_n;
                ag <= gray(ab_n);
            end
            if (r_pop)   ra <= {ra[DEPTH-2:0], ra[DEPTH-1]};
            n       <= n + (LGD+1)'(a_valid) - (LGD+1)'(r_pop);
            r_valid <= a_valid | (n > (LGD+1)'(1)) | (r_valid & !r_pop);
            if (use_cr) begin
                sb <= sb_n;
                sg <= gray(sb_n);
            end
        end

    // ---- credits, sending
    wire              open;
    wire  [OQ-1:0]    load, shift;
    hello_tx #(.PER(PER), .DEPTH(DEPTH)) u_tx (.clk, .rst_n, .cy(), .hear, .heard(heard_s), .open, .give(r_pop), .cr_o(lo_cr));
    link_send #(.OQ(OQ)) u_send (.clk, .rst_n, .t_valid, .t_ready, .may(cg_s != sg), .use_cr, .lo_v, .load, .shift);
    link_clk u_clk (.clk, .rst_n, .lo_clk);
    assign stat   = {1'b0, up_s, 6'b0};

    // ---- data path, as in ss_port
    wire [DEPTH-1:0] we = {DEPTH{li_v}} & wq;
    link_in  #(.B(HW), .DEPTH(DEPTH), .LOOK(1'b1)) u_hi (.li_clk, .we, .li_d(li_d[D +: HW]), .rsel(ra), .r_d(r_d[D +: HW]), .asel(wa), .a_d(a_h));
    link_out #(.B(HW), .OQ(OQ)) u_ho (.clk, .load, .shift, .t_d(t_d[D +: HW]), .lo_d(lo_d[D +: HW]));
    for (genvar i = 0; i < D; i += SLICE) begin : g_s
        localparam int B = D - i < SLICE ? D - i : SLICE;
        link_in  #(.B(B), .DEPTH(DEPTH)) u_i (.li_clk, .we, .li_d(li_d[i +: B]), .rsel(ra), .r_d(r_d[i +: B]), .asel('0), .a_d());
        link_out #(.B(B), .OQ(OQ)) u_o (.clk, .load, .shift, .t_d(t_d[i +: B]), .lo_d(lo_d[i +: B]));
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_place:  assert property (@(posedge clk) disable iff (!rst_n) a_valid |-> n < (LGD+1)'(DEPTH)) else $error("gray_port: input queue overflows");
    a_open:   assert property (@(posedge clk) disable iff (!rst_n) a_valid |-> open) else $error("gray_port: a word before the first credit");
    a_pop:    assert property (@(posedge clk) disable iff (!rst_n) r_pop |-> r_valid) else $error("gray_port: pop without a word");
    a_send:   assert property (@(posedge clk) disable iff (!rst_n) use_cr |-> cg_s != sg) else $error("gray_port: word without a credit");
    a_wgray:  assert property (@(posedge li_clk) disable iff (!li_rst_n) $onehot0(wg ^ $past(wg))) else $error("gray_port: pointer jumps");
    a_cgray:  assert property (@(posedge li_clk) disable iff (!li_rst_n) $onehot0(cg ^ $past(cg))) else $error("gray_port: pointer jumps");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

// link_rep: one station of a long link, one way. A register for every wire; the clock passes through inverted, so every station takes the data in the
// middle again and costs half a cycle. The two bits with a meaning have a reset; a station may leave it at any time (link_hello.sv).
// Its clock has to stand still until then (link_clk): the far end answers "I hear you" as soon as the clock runs, and credits sent into a station
// in reset are lost.
module link_rep #(
    parameter int W = 132
) (
    input  wire             rst_ni,             // from anywhere
    input  wire             ci_clk,
    input  wire             ci_v,
    input  wire             ci_cr,
    input  wire  [W-1:0]    ci_d,
    output wire             co_clk,
    output logic            co_v,
    output logic            co_cr,
    output logic [W-1:0]    co_d
);
    wire rst_n;
    soc_rst u_rst (.clk(ci_clk), .rst_ni, .rst_no(rst_n));
    link_clk u_clk (.clk(ci_clk), .rst_n, .lo_clk(co_clk));
    always_ff @(posedge ci_clk or negedge rst_n)
        if (!rst_n) {co_v, co_cr} <= 2'b00;
        else        {co_v, co_cr} <= {ci_v, ci_cr};
    always_ff @(posedge ci_clk) if (ci_v) co_d <= ci_d;
endmodule
`default_nettype wire
