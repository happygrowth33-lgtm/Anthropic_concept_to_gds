// mem_link: the near link of a memory port, 22 to 24 mm between node and end (soc.md, 6.2). One module for each side; between them any number of
// link_rep (gray_port.sv). The two sides have clocks of their own.
//
// To the end: a beat of a write and a request for a block side by side in one word. To the node: words of a block, 7 in 8 beats, and "one more word is
// stored". Everything has its place at the other side before it leaves: 32 words and 32 requests at the end, 32 blocks at the node. So the link has no
// credits and no queues of its own: the clock that comes with the words writes them straight into the read buffer or the word store (RAMs with a clock for
// each port), and only their number goes to the other clock, as a Gray pointer. The two clocks may have any ratio.
// hbm_ctrl can give a word in every cycle and cannot be stopped, the link takes 7 in 8 cycles: 64 words of room stand before the packer, and a request goes
// on to hbm_ctrl only when everything that may come has a place there.
`default_nettype none
// mem_link_start: the two sides find each other. The clock of the other side runs only when it and every station on the way are out of reset; then our
// receiver works, and we say so over the wire cr, for as long as we run.
module mem_link_start (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             li_clk,
    input  wire             li_cr,
    output wire             li_rst_n,                   // for the receiver
    output logic            lo_cr,
    output logic            up                          // both receivers work: words may leave
);
    logic alive, cr_q;
    wire  hear, heard;
    soc_rst u_rst (.clk(li_clk), .rst_ni(rst_n), .rst_no(li_rst_n));
    always_ff @(posedge li_clk or negedge li_rst_n)
        if (!li_rst_n) {alive, cr_q} <= 2'b00;
        else           {alive, cr_q} <= {1'b1, li_cr};
    soc_sync3 #(.W(2)) u_s (.clk, .rst_n, .d({alive, cr_q}), .q({hear, heard}));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {lo_cr, up} <= 2'b00;
        else        {lo_cr, up} <= {hear, hear && heard};
endmodule

// mem_link_count: things that happen in one clock are counted out in another one. At most 2^LG of them may wait or be on the way, and as
// many places have their data; place r was written at least two cycles before `some` says so.
module mem_link_count #(
    parameter int LG = 5
) (
    input  wire             wclk,
    input  wire             wrst_n,
    input  wire             put,
    output wire  [LG-1:0]   w,                          // place of the next one
    input  wire             clk,
    input  wire             rst_n,
    output wire             some,                       // there is one more
    input  wire             get,                        // it is taken; get = some takes one per cycle
    output wire  [LG-1:0]   r                           // its place
);
    function automatic logic [LG:0] gray(input logic [LG:0] b);
        return b ^ (b >> 1);
    endfunction
    logic [LG:0] wb, wg, ab, ag;
    wire  [LG:0] wg_s, wb_n = wb + 1'b1, ab_n = ab + 1'b1;
    always_ff @(posedge wclk or negedge wrst_n)
        if (!wrst_n)  {wb, wg} <= '0;
        else if (put) {wb, wg} <= {wb_n, gray(wb_n)};
    soc_sync3 #(.W(LG+1)) u_s (.clk, .rst_n, .d(wg), .q(wg_s));
    assign some = wg_s != ag;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)   {ab, ag} <= '0;
        else if (get) {ab, ag} <= {ab_n, gray(ab_n)};
    assign w = wb[LG-1:0];
    assign r = ab[LG-1:0];
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_gray:  assert property (@(posedge wclk) disable iff (!wrst_n) $onehot0(wg ^ $past(wg))) else $error("mem_link: pointer jumps");
    a_place: assert property (@(posedge clk) disable iff (!rst_n) (LG+1)'(wb - ab) <= (LG+1)'(1 << LG)) else $error("mem_link: more on the way than places");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

module mem_link_n import mem_pkg::*; #(
    parameter int MD  = 2048,
    localparam int BA_N = A_W - BLK_LG,
    localparam int SB   = TAG_W + 1 + 4,
    localparam int NW   = 1 + KQ_W + 1 + UP_W,          // bits of a word to the end
    localparam int EW   = 3 + SB + 7 * MD / 8           // to the node
) (
    input  wire                 clk,
    input  wire                 rst_n,
    output wire                 up,                     // the link runs
    // node
    input  wire                 up_valid,
    output wire                 up_ready,
    input  wire  [UP_W-1:0]     up_d,
    output wire                 up_ok,
    input  wire                 kq_valid,
    output wire                 kq_ready,
    input  wire  [BA_N-1:0]     kq_block,
    input  wire  [TAG_W-1:0]    kq_tag,
    input  wire  [15:0]         kq_mask,
    output logic                dn_valid,               // the last word of this tag stands in the read buffer
    output logic [TAG_W-1:0]    dn_tag,
    // read buffer, in the clock li_clk
    output wire                 rb_we,
    output wire  [TAG_W+3:0]    rb_waddr,
    output wire  [MD-1:0]       rb_wdata,
    // wires
    output wire                 lo_clk,
    output logic                lo_v,
    output wire                 lo_cr,
    output logic [NW-1:0]       lo_d,
    input  wire                 li_clk,
    input  wire                 li_v,
    input  wire                 li_cr,
    input  wire  [EW-1:0]       li_d
);
    wire          li_rst_n;
    mem_link_start u_start (.clk, .rst_n, .li_clk, .li_cr, .li_rst_n, .lo_cr, .up);
    link_clk u_clk (.clk, .rst_n, .lo_clk);
    assign up_ready = up;
    assign kq_ready = up;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) lo_v <= 1'b0;
        else        lo_v <= up && (up_valid || kq_valid);
    always_ff @(posedge clk) if (up_valid || kq_valid) lo_d <= {kq_valid, kq_mask, kq_tag, kq_block, up_valid, up_d};

    // clock of the words
    logic                   b_ok, b_v, b_first;
    logic [SB-1:0]          b_s;
    logic [7*MD/8-1:0]      b_d;
    wire                    w_last;
    always_ff @(posedge li_clk or negedge li_rst_n)
        if (!li_rst_n) {b_ok, b_v} <= 2'b00;
        else           {b_ok, b_v} <= {2{li_v}} & li_d[EW-1 -: 2];
    always_ff @(posedge li_clk) if (li_v) {b_first, b_s, b_d} <= li_d[EW-3:0];
    beat_unpack #(.W(MD), .SB(SB)) u_unpack (.clk(li_clk), .rst_n(li_rst_n), .i_valid(b_v), .i_first(b_first), .i_d(b_d), .i_s(b_s),
        .o_valid(rb_we), .o_d(rb_wdata), .o_s({rb_waddr[4 +: TAG_W], w_last, rb_waddr[3:0]}));
    wire                    done = rb_we && w_last;
    logic [TAG_W-1:0]       tags [1 << TAG_W];          // complete ones, in their order
    wire  [TAG_W-1:0]       tw, tr;
    always_ff @(posedge li_clk) if (done) tags[tw] <= rb_waddr[4 +: TAG_W];

    // clock of the node
    wire                    d_some;
    mem_link_count #(.LG(TAG_W)) u_dn (.wclk(li_clk), .wrst_n(li_rst_n), .put(done), .w(tw), .clk, .rst_n, .some(d_some), .get(d_some), .r(tr));
    mem_link_count #(.LG(WO_LG)) u_ok (.wclk(li_clk), .wrst_n(li_rst_n), .put(b_ok), .w(), .clk, .rst_n, .some(up_ok), .get(up_ok), .r());
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) dn_valid <= 1'b0;
        else        dn_valid <= d_some;
    always_ff @(posedge clk) if (d_some) dn_tag <= tags[tr];
endmodule

module mem_link_e import mem_pkg::*; #(
    parameter int MD  = 2048,
    localparam int BA_N = A_W - BLK_LG,
    localparam int QW   = MD / 4,
    localparam int SB   = TAG_W + 1 + 4,
    localparam int NW   = 1 + KQ_W + 1 + UP_W,
    localparam int EW   = 3 + SB + 7 * MD / 8,
    localparam int DF_LG = 6
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // mem_end
    output wire                 up_valid,               // one more word stands in the word store
    input  wire                 up_ok,
    output wire                 kq_valid,
    output wire  [BA_N-1:0]     kq_block,
    output wire  [TAG_W-1:0]    kq_tag,
    output wire  [15:0]         kq_mask,
    input  wire                 dn_valid,
    input  wire  [TAG_W-1:0]    dn_tag,
    input  wire  [3:0]          dn_word,
    input  wire                 dn_last,
    input  wire  [MD-1:0]       dn_d,
    // word store, in the clock li_clk
    output wire  [3:0]          ws_we,
    output wire  [WO_LG-1:0]    ws_waddr,
    output wire  [QW+6:0]       ws_wdata,
    // wires
    output wire                 lo_clk,
    output logic                lo_v,
    output wire                 lo_cr,
    output logic [EW-1:0]       lo_d,
    input  wire                 li_clk,
    input  wire                 li_v,
    input  wire                 li_cr,
    input  wire  [NW-1:0]       li_d,
    // RAM: words before the packer
    output wire                 df_we,
    output wire  [DF_LG-1:0]    df_waddr,
    output wire  [MD+SB-1:0]    df_wdata,
    output wire                 df_re,
    output wire  [DF_LG-1:0]    df_raddr,
    input  wire  [MD+SB-1:0]    df_rdata
);
    wire                    li_rst_n;
    // `up` is not looked at: whatever leaves here answers something, and the node asks for nothing before its own receiver works
    mem_link_start u_start (.clk, .rst_n, .li_clk, .li_cr, .li_rst_n, .lo_cr, .up());
    link_clk u_clk (.clk, .rst_n, .lo_clk);

    // clock of the words
    logic                   l_kq, l_up;
    logic [KQ_W-1:0]        l_k;
    logic [UP_W-1:0]        l_d;
    logic [1:0]             beat;
    always_ff @(posedge li_clk or negedge li_rst_n)
        if (!li_rst_n) {l_kq, l_up, beat} <= '0;
        else begin
            {l_kq, l_up} <= {li_v && li_d[NW-1], li_v && li_d[UP_W]};
            if (l_up) beat <= beat + 1'b1;
        end
    always_ff @(posedge li_clk) if (li_v) {l_k, l_d} <= {li_d[UP_W+1 +: KQ_W], li_d[UP_W-1:0]};
    assign ws_we    = {4{l_up}} & (4'd1 << beat);
    assign ws_wdata = {l_d[UP_W-1 -: 7], l_d[QW-1:0]};
    logic [KQ_W-1:0]        kf [1 << TAG_W];
    wire  [TAG_W-1:0]       kw, kr;
    always_ff @(posedge li_clk) if (l_kq) kf[kw] <= l_k;

    // clock of the end
    mem_link_count #(.LG(WO_LG)) u_up (.wclk(li_clk), .wrst_n(li_rst_n), .put(l_up && beat == 2'd3), .w(ws_waddr), .clk, .rst_n,
        .some(up_valid), .get(up_valid), .r());

    // A request goes on when 8 x (words that wait here) + (words that are asked for and have not come) leaves room: while words wait, the packer takes 7 of
    // the 8 that can come in 8 cycles, so an eighth of what is still to come can pile up on top of what waits. Two places are for the way into the RAM.
    wire                    k_some, k_get;
    logic                   k_v;
    logic [KQ_W-1:0]        k_q;
    logic [4:0]             k_n;                        // words of this request
    logic [TAG_W+4:0]       due;                        // words that are asked for and have not come
    logic [DF_LG:0]         df_n;                       // words that wait
    wire                    df_get;
    assign {kq_mask, kq_tag, kq_block} = k_q;
    always_comb begin
        k_n = '0;
        for (int i = 0; i < 16; i++) k_n += 5'(kq_mask[i]);
    end
    assign kq_valid = k_v && 12'(due) + 12'(k_n) + 12'({df_n, 3'd0}) <= 12'(8 * ((1 << DF_LG) - 2));
    assign k_get    = k_some && (!k_v || kq_valid);
    mem_link_count #(.LG(TAG_W)) u_kq (.wclk(li_clk), .wrst_n(li_rst_n), .put(l_kq), .w(kw), .clk, .rst_n, .some(k_some), .get(k_get), .r(kr));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {k_v, due, df_n} <= '0;
        else begin
            k_v  <= k_get || (k_v && !kq_valid);
            due  <= due + (kq_valid ? (TAG_W+5)'(k_n) : '0) - (TAG_W+5)'(dn_valid);
            df_n <= df_n + (DF_LG+1)'(dn_valid) - (DF_LG+1)'(df_get);
        end
    always_ff @(posedge clk) if (k_get) k_q <= kf[kr];

    wire                    f_valid, f_ready, p_valid, p_first;
    wire  [SB-1:0]          p_s;
    wire  [7*MD/8-1:0]      p_d;
    assign df_we    = dn_valid;
    assign df_wdata = {dn_tag, dn_last, dn_word, dn_d};
    assign df_get   = f_valid && f_ready;
    mem_fifo_ptr #(.LG(DF_LG)) u_f (.clk, .rst_n, .put(dn_valid), .waddr(df_waddr), .full(), .re(df_re), .raddr(df_raddr), .valid(f_valid), .get(df_get));
    beat_pack #(.W(MD), .SB(SB)) u_pack (.clk, .rst_n, .i_valid(f_valid), .i_ready(f_ready), .i_d(df_rdata[MD-1:0]), .i_s(df_rdata[MD +: SB]),
        .o_valid(p_valid), .o_ready(1'b1), .o_first(p_first), .o_d(p_d), .o_s(p_s));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) lo_v <= 1'b0;
        else        lo_v <= p_valid || up_ok;
    always_ff @(posedge clk) if (p_valid || up_ok) lo_d <= {up_ok, p_valid, p_first, p_s, p_d};
endmodule
`default_nettype wire
