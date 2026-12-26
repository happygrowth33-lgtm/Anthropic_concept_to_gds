// mem_link: the near link of a memory port, 22 to 24 mm between node and end (soc.md, 6.2). One module for each side, both around gray_port; between them
// any number of link_rep. The two sides have clocks of their own.
//
// To the end: a beat of a write and a request for a block side by side in one word. To the node: words of a block, 7 in 8 beats, and "one more word is
// stored". Whatever arrives has its place already (32 words and 32 requests at the end, 32 blocks at the node), so both queues are emptied at once and
// the credits of the link only pay for the way: 2^LGD places, 12 and 2 for each cycle one way.
// hbm_ctrl gives a word in every cycle for a while and cannot be stopped, the link takes 7 in 8 cycles: 64 words of room stand before the packer.
`default_nettype none
module mem_link_n import mem_pkg::*; #(
    parameter int MD  = 2048,
    parameter int LGD = 6,
    localparam int BA_N = A_W - BLK_LG,
    localparam int SB   = TAG_W + 1 + 4,
    localparam int NW   = 1 + KQ_W + 1 + UP_W,          // bits of a word to the end
    localparam int EW   = 3 + SB + 7 * MD / 8           // to the node
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // node
    input  wire                 up_valid,
    output wire                 up_ready,
    input  wire  [UP_W-1:0]     up_d,
    output logic                up_ok,
    input  wire                 kq_valid,
    output wire                 kq_ready,
    input  wire  [BA_N-1:0]     kq_block,
    input  wire  [TAG_W-1:0]    kq_tag,
    input  wire  [15:0]         kq_mask,
    output wire                 dn_valid,
    output wire  [TAG_W-1:0]    dn_tag,
    output wire  [3:0]          dn_word,
    output wire                 dn_last,
    output wire  [MD-1:0]       dn_d,
    // wires
    output wire                 lo_clk, lo_v, lo_cr,
    output wire  [NW-1:0]       lo_d,
    input  wire                 li_clk, li_v, li_cr,
    input  wire  [EW-1:0]       li_d,
    output wire  [7:0]          stat                    // [6] the link is up
);
    localparam int W = NW > EW ? NW : EW;               // gray_port has the same width both ways: the rest is 0 and disappears in synthesis
    wire          t_ready, r_valid;
    wire [W-1:0]  lo_all, r_d;
    assign up_ready = t_ready;
    assign kq_ready = t_ready;
    assign lo_d     = lo_all[NW-1:0];
    gray_port #(.W(W), .HW(8), .LGD(LGD)) u_port (.clk, .rst_n, .t_valid(up_valid || kq_valid), .t_ready, .t_d(W'({kq_valid, kq_mask, kq_tag, kq_block, up_valid, up_d})),
        .a_valid(), .a_h(), .r_valid, .r_pop(r_valid), .r_d, .lo_clk, .lo_v, .lo_cr, .lo_d(lo_all), .li_clk, .li_v, .li_cr, .li_d(W'(li_d)), .stat);

    // a register before the unpacker: the queue of the port is read through a wide choice
    logic                   b_v, b_first;
    logic [SB-1:0]          b_s;
    logic [7*MD/8-1:0]      b_d;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {up_ok, b_v} <= 2'b00;
        else        {up_ok, b_v} <= {r_valid && r_d[EW-1], r_valid && r_d[EW-2]};
    always_ff @(posedge clk) if (r_valid && r_d[EW-2]) {b_first, b_s, b_d} <= r_d[EW-3:0];
    beat_unpack #(.W(MD), .SB(SB)) u_unpack (.clk, .rst_n, .i_valid(b_v), .i_first(b_first), .i_d(b_d), .i_s(b_s), .o_valid(dn_valid), .o_d(dn_d), .o_s({dn_tag, dn_last, dn_word}));
endmodule

module mem_link_e import mem_pkg::*; #(
    parameter int MD  = 2048,
    parameter int LGD = 6,
    localparam int BA_N = A_W - BLK_LG,
    localparam int SB   = TAG_W + 1 + 4,
    localparam int NW   = 1 + KQ_W + 1 + UP_W,
    localparam int EW   = 3 + SB + 7 * MD / 8,
    localparam int DF_LG = 6
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // mem_end
    output wire                 up_valid,
    input  wire                 up_ready,
    output wire  [UP_W-1:0]     up_d,
    input  wire                 up_ok,
    output wire                 kq_valid,
    input  wire                 kq_ready,
    output wire  [BA_N-1:0]     kq_block,
    output wire  [TAG_W-1:0]    kq_tag,
    output wire  [15:0]         kq_mask,
    input  wire                 dn_valid,
    input  wire  [TAG_W-1:0]    dn_tag,
    input  wire  [3:0]          dn_word,
    input  wire                 dn_last,
    input  wire  [MD-1:0]       dn_d,
    // wires
    output wire                 lo_clk, lo_v, lo_cr,
    output wire  [EW-1:0]       lo_d,
    input  wire                 li_clk, li_v, li_cr,
    input  wire  [NW-1:0]       li_d,
    output wire  [7:0]          stat,
    // RAM: words before the packer
    output wire                 df_we,
    output wire  [DF_LG-1:0]    df_waddr,
    output wire  [MD+SB-1:0]    df_wdata,
    output wire                 df_re,
    output wire  [DF_LG-1:0]    df_raddr,
    input  wire  [MD+SB-1:0]    df_rdata
);
    localparam int W = NW > EW ? NW : EW;
    wire            t_ready, r_valid, h_kq, h_up;
    wire [W-1:0]    lo_all, r_d;
    assign {h_kq, kq_mask, kq_tag, kq_block, h_up, up_d} = r_d[NW-1:0];
    // both parts of a word have their place at the end, so the readies are always 1 (assertion in mem_end); if not, the word waits as a whole
    wire            r_pop = r_valid && (!h_kq || kq_ready) && (!h_up || up_ready);
    assign kq_valid = r_pop && h_kq;
    assign up_valid = r_pop && h_up;
    assign lo_d     = lo_all[EW-1:0];

    wire                    f_valid, f_ready, p_valid, p_first;
    wire  [SB-1:0]          p_s;
    wire  [7*MD/8-1:0]      p_d;
    assign df_we    = dn_valid;
    assign df_wdata = {dn_tag, dn_last, dn_word, dn_d};
    mem_fifo_ptr #(.LG(DF_LG)) u_f (.clk, .rst_n, .put(dn_valid), .waddr(df_waddr), .full(), .re(df_re), .raddr(df_raddr), .valid(f_valid), .get(f_valid && f_ready));
    beat_pack #(.W(MD), .SB(SB)) u_pack (.clk, .rst_n, .i_valid(f_valid), .i_ready(f_ready), .i_d(df_rdata[MD-1:0]), .i_s(df_rdata[MD +: SB]),
        .o_valid(p_valid), .o_ready(t_ready), .o_first(p_first), .o_d(p_d), .o_s(p_s));

    logic [WO_LG:0]         okn;                        // words that are stored and not reported yet
    wire                    ok_any = okn != '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) okn <= '0;
        else        okn <= okn + (WO_LG+1)'(up_ok) - (WO_LG+1)'(ok_any && t_ready);
    gray_port #(.W(W), .HW(8), .LGD(LGD)) u_port (.clk, .rst_n, .t_valid(p_valid || ok_any), .t_ready, .t_d(W'({ok_any, p_valid, p_first, p_s, p_d})),
        .a_valid(), .a_h(), .r_valid, .r_pop, .r_d, .lo_clk, .lo_v, .lo_cr, .lo_d(lo_all), .li_clk, .li_v, .li_cr, .li_d(W'(li_d)), .stat);
endmodule
`default_nettype wire
