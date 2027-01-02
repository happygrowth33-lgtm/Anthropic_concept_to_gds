// mem_pkg: what the two halves of a memory port share: widths, a request as the queue of the node keeps it, the table of the write places.
`default_nettype none
package mem_pkg;
    import soc_rec_pkg::*;

    localparam int A_W    = 25;                 // word of 256 bytes in the port
    localparam int BLK_LG = 4;                  // words of a 4 KiB block
    localparam int TAG_W  = 5;                  // blocks that are asked for, or stand in the read buffer, at a time
    localparam int WO_LG  = 5;                  // words on the way to HBM that are not reported as stored: each has a place at the end
    localparam int UP_AW  = 28;                 // address word that goes along with a word on its way to the end: {what, word of the port}
    localparam int UP_W   = UP_AW / 4 + 512;    // one of its four beats
    localparam logic [2:0] UP_WRITE = 3'd0, UP_CFG = 3'd1;      // what: a write; settings of hbm_ctrl
    localparam int KQ_W   = A_W - BLK_LG + TAG_W + (1 << BLK_LG);

    localparam int WP_LG  = 7;                  // 128 places for whole words
    localparam int CW_LG  = 7;                  // words of the collectors: 70 of 128 are there

    // One field of a request, with the extra bits that all fields of its packet share
    typedef struct packed {
        logic        rfar;                      // the asker sits on the other die
        logic [6:0]  members;                   // 0: no group
        logic [1:0]  conv;
        logic [1:0]  rkind;
        logic [16:0] ym;
        logic [9:0]  xm;
        logic [14:0] gidx;
        logic [16:0] place;                     // addr of the first answer
        logic [3:0]  more;                      // words less one
        logic [24:0] word;
    } field_t;
    localparam int FIELD_W = $bits(field_t);

    function automatic field_t to_field(input logic [63:0] f, input logic [63:0] ex);
        field_t t;
        t.rfar    = ex[X_REQ_RFAR_LSB];
        t.members = ex[X_REQ_MEMBERS_LSB +: X_REQ_MEMBERS_W];
        t.conv    = ex[X_REQ_CONV_LSB +: X_REQ_CONV_W];
        t.rkind   = ex[X_REQ_RKIND_LSB +: X_REQ_RKIND_W];
        t.ym      = ex[X_REQ_RYM_LSB +: X_REQ_RYM_W];
        t.xm      = ex[X_REQ_RXM_LSB +: X_REQ_RXM_W];
        t.gidx    = f[F_REQ_FIELD_GIDX_LSB +: F_REQ_FIELD_GIDX_W];
        t.place   = f[F_REQ_FIELD_PLACE_LSB +: F_REQ_FIELD_PLACE_W];
        t.more    = f[F_REQ_FIELD_WORDS_LSB +: F_REQ_FIELD_WORDS_W];
        t.word    = f[F_REQ_FIELD_WORD_LSB +: F_REQ_FIELD_WORD_W];
        return t;
    endfunction

    // Conversion (soc.md, 6.3): place of a code word behind the scale words of its block, modulo 16. conv 1: two scale words of 32 x 8 bytes, 32 bytes
    // for a code word; conv 2: one scale word, 16 bytes for a code word.
    function automatic logic [3:0] code_no(input logic [1:0] conv, input logic [3:0] w);
        return conv == 2'd1 ? w - 4'd2 : w - 4'd1;
    endfunction
    function automatic logic scale_word(input logic [1:0] conv, input logic [3:0] no);
        return conv == 2'd1 && no[3];
    endfunction

    // The words of the block that a field needs from HBM
    function automatic logic [15:0] need(input logic [1:0] conv, input logic [3:0] w, input logic [3:0] more);
        logic [15:0] m;
        m = '0;
        for (int i = 0; i < 16; i++) m[i] = 4'(i) - w <= more;
        if (conv != '0) begin
            logic [1:0] s;
            s = '0;
            for (int i = 0; i < 16; i++) if (m[i]) s[scale_word(conv, code_no(conv, 4'(i)))] = 1'b1;
            m[1:0] |= s;
        end
        return m;
    endfunction

    // The addr of the next answer; each number stays in its field, but for VEC
    function automatic logic [16:0] step(input logic [1:0] rkind, input logic [16:0] a, input logic two);
        logic [16:0] n;
        n = a;
        case (rkind)
            2'd0: n[A_BLK_WORD_LSB +: A_BLK_WORD_W] = a[A_BLK_WORD_LSB +: A_BLK_WORD_W] + (two ? 4'd2 : 4'd1);
            2'd2: n = a + (two ? 17'd2 : 17'd1);                        // all 17 bits: a vector tile keeps a number of its own above the word
            2'd3: n[5:0] = a[5:0] + 6'd4;       // read answers: a word is four packets
            default: case (a[A_OPR_LAY_LSB +: A_OPR_LAY_W])
                2'd0:    n[A_OPR_ROW_LSB +: A_OPR_ROW_W]   = a[A_OPR_ROW_LSB +: A_OPR_ROW_W] + (two ? 7'd8 : 7'd4);
                2'd1:    n[A_OPR_ROW_LSB +: A_OPR_ROW_W]   = a[A_OPR_ROW_LSB +: A_OPR_ROW_W] + (two ? 7'd4 : 7'd2);
                default: n[A_OPR_WORD_LSB +: A_OPR_WORD_W] = a[A_OPR_WORD_LSB +: A_OPR_WORD_W] + (two ? 7'd8 : 7'd4);
            endcase
        endcase
        return n;
    endfunction

    // Who owns a write place (soc.md, 5.5): 0 to 63 attention tiles, 64 to 95 vector tiles, 96 to 127 the bridge
    function automatic logic [8:0] owner(input logic [6:0] p, input logic [4:0] y_mid, input logic [3:0] x_br);     // {y 5, x 4}
        if (!p[6])      return {p[5] ? y_mid + 5'd2 + {3'd0, p[4:3]} : 5'd1 + {3'd0, p[4:3]}, {1'b0, p[2:0]} + 4'd1};
        else if (!p[5]) return {y_mid, {1'b0, p[4:2]} + 4'd1};
        else            return {y_mid, x_br};
    endfunction

    // Word of a collector: four of 16 words, three of two
    function automatic logic [CW_LG-1:0] coll_word(input logic [2:0] c, input logic [3:0] n);
        return c[2] ? {4'b1000, c[1:0], n[0]} : {1'b0, c[1:0], n};
    endfunction
    function automatic logic coll_ok(input logic [2:0] c, input logic [3:0] n);
        return !c[2] || (c != 3'd7 && n[3:1] == '0);
    endfunction

    function automatic logic [57:0] hdr_sec(input logic [3:0] kind, input logic [24:0] addr, input logic far, input logic [16:0] ym, input logic [9:0] xm);
        return {kind, addr, 1'b0, far, ym, xm};
    endfunction
endpackage

// mem_fifo_ptr: pointers of a queue whose words lie in a RAM (one cycle from re to data). The word at the output of the RAM is the head.
module mem_fifo_ptr #(parameter int LG = 6) (
    input  wire           clk,
    input  wire           rst_n,
    input  wire           put,                  // also the write enable of the RAM; not while full
    output logic [LG-1:0] waddr,
    output wire           full,
    output wire           re,
    output logic [LG-1:0] raddr,
    output logic          valid,                // the RAM shows a word, until get
    input  wire           get
);
    logic [LG:0] n;                             // words in the RAM, without the one at its output
    assign full = n[LG];
    assign re   = n != '0 && (!valid || get);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            waddr <= '0;
            raddr <= '0;
            n     <= '0;
            valid <= 1'b0;
        end else begin
            if (put) waddr <= waddr + 1'b1;
            if (re)  raddr <= raddr + 1'b1;
            n <= n + (LG+1)'(put) - (LG+1)'(re);
            if (!valid || get) valid <= n != '0;
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_put: assert property (@(posedge clk) disable iff (!rst_n) put |-> !full) else $error("mem_fifo: a word is lost");
    a_get: assert property (@(posedge clk) disable iff (!rst_n) get |-> valid) else $error("mem_fifo: get without a word");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

// mem_fifo: a small queue in registers, its head in a register of its own.
module mem_fifo #(parameter int W = 8, parameter int LG = 5) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          put,
    input  wire  [W-1:0] d,
    output wire          full,
    output wire          valid,
    input  wire          get,
    output logic [W-1:0] q
);
    wire          re;
    wire [LG-1:0] wa, ra;
    logic [W-1:0] m [1 << LG];
    mem_fifo_ptr #(.LG(LG)) u_p (.clk, .rst_n, .put, .waddr(wa), .full, .re, .raddr(ra), .valid, .get);
    always_ff @(posedge clk) begin
        if (put) m[wa] <= d;
        if (re)  q <= m[ra];
    end
endmodule
`default_nettype wire
