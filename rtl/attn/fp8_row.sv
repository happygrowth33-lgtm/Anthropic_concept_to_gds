// fp8_row: one row of the FP8 tile, 64 multipliers.
//
// A beat of 64 numbers enters per cycle and leaves to the next row one cycle later.
//  - Dot product (matrix product, key pass): the other operand is a word of the
//    operand RAM. The exact sum over a run of beats appears on y.
//  - Value pass: the beat holds four value dimensions of all 16 tokens of a block,
//    the other operand is the 16 probabilities of the block. The row makes four dot
//    products of 16 and adds each to its own running sum, which it first shifts right
//    by d (the reference of the softmax rose by d since the last block). The sums of
//    all 192 dimensions rest in the unused words of the operand RAM; every word is
//    read and written once per pass, so one read and one write port are enough.
//
//   cycle  0  v_i, b_i                    5  running sums -> RAM
//          1  RAM address, v_o, b_o       6  y
//          2  RAM data, w_i
//          3  operands registered, w_o
//
// The two operand RAMs (banks) stay outside. One bank works for the job in hand, the
// other is loaded, or emptied through the drain port, at the same time.
`default_nettype none
module fp8_row import attn_pkg::*; (
    input  wire                          clk,
    input  wire                          rst_n,
    // from the previous row; w_i belongs to the beat of two cycles ago
    input  wire                          v_i,
    input  beat_t                        b_i,
    input  wire  [NM-1:0][UN_W-1:0]      w_i,           // unpacked {s, e, sg}
    // to the next row
    output logic                         v_o,
    output beat_t                        b_o,
    output logic [NM-1:0][UN_W-1:0]      w_o,
    // drain: read an accumulator word of the bank at rest, data follow two cycles later
    input  wire                          dr_re,
    input  wire                          dr_bank,
    input  wire  [XA_W-1:0]              dr_addr,
    output logic [AW_W-1:0]              dr_data,       // zero when not asked, for an OR tree
    // load an operand word; never in a cycle in which this row writes sums (wb)
    input  wire                          ld_we,
    input  wire                          ld_bank,
    input  wire  [XA_W-1:0]              ld_addr,
    input  wire  [AW_W-1:0]              ld_data,       // only the part that shares wires with the sums
    output logic                         wb,
    // operand RAMs, one read and one write port each
    output logic [1:0]                   m_re,
    output logic [1:0][XA_W-1:0]         m_raddr,
    input  wire  [1:0][NM*8-1:0]         m_rdata,
    output logic [1:0]                   m_we,
    output logic [XA_W-1:0]              m_waddr,
    output logic [AW_W-1:0]              m_wdata,
    // probabilities, shift and denominator from the exponential unit
    input  wire  [NT-1:0][P_W-1:0]       p_i,
    input  wire  [D_W-1:0]               d_i,
    input  wire  [DEN_W-1:0]             den_i,
    // exact sums: to the exponential unit (att) or out of the tile
    output logic                         y_v,
    output logic                         y_att,
    output logic                         y_j0,
    output logic                         y_msk,
    output logic [Y_W-1:0]               y
);
    // ---------------------------------------------------------------- control
    logic  [5:1] v;
    beat_t       b1, b2, b3, b4, b5;
    logic        dr1, dr1_bank;
    logic  [1:0] dr2;
    logic  [XA_W-1:0] dr1_addr;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            v     <= '0;
            v_o   <= 1'b0;
            y_v   <= 1'b0;
            dr1   <= 1'b0;
            dr2   <= '0;
        end else begin
            v     <= {v[4:1], v_i};
            v_o   <= v_i && b_i.tok > TOK_W'(1);        // rows that are not needed stay quiet
            y_v   <= v[5] && !b5.vp && b5.last;
            dr1   <= dr_re;
            dr2   <= {dr1 & dr1_bank, dr1 & ~dr1_bank};
        end
    always_ff @(posedge clk) begin
        if (v_i) begin
            b1      <= b_i;
            b1.tok  <= b_i.tok - 1'b1;
        end
        b2 <= b1;
        b3 <= b2;
        b4 <= b3;
        b5 <= b4;
        if (dr_re) begin
            dr1_bank <= dr_bank;
            dr1_addr <= dr_addr;
        end
    end
    assign b_o = b1;

    // ------------------------------------------------------------- operand RAMs
    // The first block of a job starts from zero and need not read its sums.
    logic rd;
    assign rd = v[1] && !(b1.vp && b1.j0);
    always_comb
        for (int k = 0; k < 2; k++) begin
            m_re[k]    = (rd && b1.bank == 1'(k)) || (dr1 && dr1_bank == 1'(k));
            m_raddr[k] = dr1 && dr1_bank == 1'(k) ? dr1_addr : b1.addr;
        end
    logic [NG-1:0][ACC_W-1:0] s;
    assign wb      = v[5] && b5.vp;
    // The path from the load port to the RAM is a multiplexer without a register: the
    // tile registers the load bus for a group of rows, 512 flip-flops per row would be waste.
    // The denominator passes it too; it comes straight from a register of the exponential unit.
    always_comb
        for (int k = 0; k < 2; k++) m_we[k] = wb ? b5.bank == 1'(k) : ld_we && ld_bank == 1'(k);
    assign m_waddr = wb ? b5.addr : ld_addr;
    assign m_wdata = wb ? {den_i, s} : ld_data;
    // Likewise the drained word goes out without a register; attn_gather has one.
    assign dr_data = ({AW_W{dr2[0]}} & m_rdata[0][AW_W-1:0]) | ({AW_W{dr2[1]}} & m_rdata[1][AW_W-1:0]);

    // ---------------------------------------------------------------- operands
    logic [NM*8-1:0]          rd_word, x_code;
    logic [NM-1:0][UN_W-1:0]  x_q;
    logic [NG-1:0][ACC_W-1:0] acc_q;
    logic [D_W-1:0]           d_q;
    logic                     take_p;
    assign rd_word = b2.bank ? m_rdata[1] : m_rdata[0];
    assign take_p  = b2.vp && b2.first;                 // held for the whole pass
    always_comb
        for (int i = 0; i < NM; i++) x_code[i*8 +: 8] = b2.vp ? {1'b0, p_i[i % NT]} : rd_word[i*8 +: 8];
    always_ff @(posedge clk) begin
        w_o   <= w_i;
        acc_q <= rd_word[NG*ACC_W-1:0];
        if (v[2] && (!b2.vp || b2.first))
            for (int i = 0; i < NM; i++) x_q[i] <= unpack(x_code[i*8 +: 8]);
        if (v[2] && take_p) d_q <= d_i;
    end

    // ------------------------------------------------------- four dot products
    logic en;
    assign en = v[3] && b3.vp && !b3.j0;
    for (genvar g = 0; g < NG; g++) begin : g_dot
        fp8_dot16 u_dot (.clk, .w(w_o[g*NT +: NT]), .x(x_q[g*NT +: NT]), .acc(acc_q[g]), .en, .d(d_q), .s(s[g]));
    end

    // -------------------------------------------------- one dot product of many
    // Each part is below 2**40 in size, 41 bits with its sign. With the sign bits inverted they
    // are positive, and the 4 * 2**40 too much come off the old sum: no sign extension in the adders.
    localparam int S_W = 41;
    logic [NG-1:0][S_W-1:0] sp;
    logic [Y_W-1:0]         y_old, sum;
    logic [S_W-1:0]         t0, t1;
    logic [Y_W-1:0]         r0, r1, q0, q1;
    always_comb begin
        for (int g = 0; g < NG; g++) sp[g] = {~s[g][S_W-1], s[g][S_W-2:0]};
        y_old = b5.first ? '0 : y;
        y_old[Y_W-1:S_W+1] = y_old[Y_W-1:S_W+1] - 1'b1;
    end
    attn_csa #(.W(S_W)) u_t (.a(sp[0]), .b(sp[1]), .c(sp[2]), .s(t0), .g(t1));                // -> complements
    attn_csa #(.W(Y_W)) u_r (.a({{(Y_W-S_W){1'b1}}, t0}), .b({{(Y_W-S_W-1){1'b1}}, t1, 1'b1}),
                             .c(~y_old), .s(r0), .g(r1));                                    // -> true
    attn_csa #(.W(Y_W)) u_q (.a(r0), .b({r1[Y_W-2:0], 1'b0}), .c(Y_W'(sp[3])), .s(q0), .g(q1)); // -> complements
    // ~(~a + ~b + 1) = a + b
    attn_add #(.W(Y_W), .INV(1'b1)) u_y (.a(q0), .b({q1[Y_W-2:0], 1'b1}), .ci(1'b1), .s(sum));
    always_ff @(posedge clk) begin
        if (v[5] && !b5.vp) y <= sum;
        y_att <= b5.att;
        y_j0  <= b5.j0;
        y_msk <= b5.msk;
    end

`ifndef SYNTHESIS
    // Codes 0x7F and 0xFF (not a number) must never arrive.
    logic nan_w, nan_x;
    always_comb begin
        nan_w = 1'b0;
        nan_x = 1'b0;
        for (int i = 0; i < NM; i++) begin
            nan_w |= &w_i[i][7:0];
            nan_x |= &x_code[i*8 +: 7];
        end
    end
    /* verilator lint_off SYNCASYNCNET */
    a_nan_w: assert property (@(posedge clk) disable iff (!rst_n) v[2] |-> !nan_w);
    a_nan_x: assert property (@(posedge clk) disable iff (!rst_n) v[2] |-> !nan_x);
    // The sums win the write port; a load in the same cycle would be lost.
    a_load:  assert property (@(posedge clk) disable iff (!rst_n) !(wb && ld_we));
    // Stream and drain never want the same RAM.
    a_drain: assert property (@(posedge clk) disable iff (!rst_n) !(rd && dr1 && b1.bank == dr1_bank));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
