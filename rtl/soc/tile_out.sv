// tile_out: takes the results of attn_tile, rounds them, gathers words of 256 bytes and stores them in HBM.
//
//   y (sums, one port per NR rows) --> normal form, rounding --+--> RAM per port, two pages --> words, in any order --> mi (HWR)
//   o (attention, BF16)  ------------> x 2^rexp, rounding -----+                                   ^
//                                                                busy bits of the places <-- ACK --+--> end of a record
//
// Sums come output by output and inside an output row by row, so a word of a row is complete only after 128 (BF16) or 256 (E4M3) outputs of all rows. A page holds one word of every row
// of its port; while one page leaves, the other one fills. Any word of a page may go first: one whose port has our place free. A record has ended when every word has its ACK.
// Results come in the order of the jobs (go_*): y and o take turns in this order.
`default_nettype none
module tile_out import soc_rec_pkg::*, tile_pkg::*; #(
    parameter int DIE_LG  = 1,                  // bits of a token number below its set: {die, vector tile, half, low 2}
    parameter int VT_LG   = 3,
    parameter int HALF_LG = 1,
    parameter int COL_LG  = 3,                  // tiles in a row of tiles, log2
    parameter int PORT_LG = 4,                  // ports of a half, log2
    parameter int NEAR0   = 5,                  // rows of the ports: near and far row of half 0, of half 1
    parameter int FAR0    = 0,
    parameter int NEAR1   = 7,
    parameter int FAR1    = 12,
    parameter int NR      = 64,                 // rows per result port, at most ROWS
    localparam int R_W    = DIE_LG + VT_LG + HALF_LG + 2,
    localparam int ROWS   = 1 << R_W,
    localparam int NP     = ROWS / NR,
    localparam int YR_W   = $clog2(NR),
    localparam int MA_W   = YR_W + 4            // RAM of a port: {page, row, 32 bytes}
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire                             die,
    input  wire                             half,       // of this tile
    input  wire  [5:0]                      tile,       // number of this tile in the die: 32 half + 8 (row in the half) + x - 1
    // what a record does with its results; before its job
    input  wire                             ctx_valid,
    input  wire  [QN_LG-1:0]                ctx_slot,
    input  wire  ctx_t                      ctx,
    input  wire                             go_valid,   // attn_tile has taken the job of this record
    input  wire  [QN_LG-1:0]                go_slot,
    // results of attn_tile
    input  wire  [NP-1:0]                   y_valid,
    output logic [NP-1:0]                   y_ready,
    input  wire  [NP-1:0][15:0]             y_out,
    input  wire  [NP-1:0][YR_W-1:0]         y_row,
    input  wire  [NP-1:0]                   y_last,
    input  wire  [NP-1:0][51:0]             y_data,
    input  wire                             o_valid,
    output logic                            o_ready,
    input  wire  [R_W-1:0]                  o_row,
    input  wire  [5:0]                      o_word,
    input  wire                             o_last,
    input  wire  [3:0][15:0]                o_data,
    // RAM of every port: 32 lanes of one byte, 2**MA_W rows, one cycle
    output logic [NP-1:0][31:0]             m_we,
    output logic [NP-1:0][MA_W-1:0]         m_wa,
    output logic [NP-1:0][31:0][7:0]        m_wd,
    output logic [NP-1:0]                   m_re,
    output logic [MA_W-1:0]                 m_ra,
    input  wire  [NP-1:0][31:0][7:0]        m_rd,
    // words out: memory plane
    output logic                            mi_valid,
    input  wire                             mi_ready,
    output logic [2115:0]                   mi_d,
    // places that come back
    input  wire                             ack_own,    // a port of this die has stored our word
    input  wire  [4:0]                      ack_port,   // {half, port}
    input  wire                             ack_far,    // the other die has stored word ack_i
    input  wire  [1:0]                      ack_i,
    output logic                            end_valid,  // everything of this record is stored
    output logic [QN_LG-1:0]                end_slot,
    output logic                            bad_ack,    // an ACK for a place that was not in use
    output logic                            wait_place  // a word is ready and its port has no place: for counters
);
    localparam int NQ   = 1 << QN_LG;
    localparam int ID_W = R_W + 1;                      // word of the buffer: {page, port, row}
    localparam int P_W  = NP > 1 ? $clog2(NP) : 1;

    // ------------------------------------------------------------ records and the order of their results
    ctx_t [NQ-1:0]                 cx;
    logic [NQ-1:0][QN_LG-1:0]      jq;                  // jobs in their order
    logic [QN_LG:0]                jw;
    logic [NP-1:0][QN_LG:0]        jp;                  // job whose results a port gives now
    always_ff @(posedge clk) begin
        if (ctx_valid) cx[ctx_slot] <= ctx;
        if (go_valid)  jq[jw[QN_LG-1:0]] <= go_slot;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) jw <= '0;
        else        jw <= jw + (QN_LG+1)'(go_valid);

    // ------------------------------------------------------------ pages
    logic [NP-1:0][1:0]            pg_busy;             // in use from its first number until its last word has been read
    logic [NP-1:0][1:0]            pg_full;             // no more words will come into it
    logic [NP-1:0][1:0][QN_LG-1:0] pg_slot;
    logic [NP-1:0][1:0][8:0]       pg_w;                // number of the word in the line
    logic [NP-1:0][1:0][YR_W:0]    pg_n;                // words written and not yet read for the last time
    logic [NP-1:0]                 wp;                  // page that is filled now
    logic [1:0][ROWS-1:0]          pend;                // words that wait to be sent
    logic [1:0][ROWS-1:0]          second;              // the copy for this die is on its way, the other one is missing

    // ------------------------------------------------------------ attention: four numbers per cycle, the rows one after another
    // As many registers as in the way of the sums, so that the order at the RAM is the order of the jobs.
    typedef struct packed {
        logic                     e4;
        logic                     page;
        logic [YR_W-1:0]          row;
        logic [2:0]               grp;                  // 32 bytes of the word
        logic [4:0]               lane;                 // first byte of these
        logic                     done;                 // the word is complete
        logic                     full;                 // .. and with it the page
    } tag_t;
    logic [NP-1:0]                 is_att;
    logic                          o_go, o_e4, o_first, o_end;
    logic [P_W-1:0]                o_port;
    logic [YR_W-1:0]               o_r;
    ctx_t                          o_cx;
    logic [4:1]                    ov;
    tag_t [4:1]                    ot;
    logic [4:1][P_W-1:0]           op;
    logic [2:1][3:0][15:0]         od;
    logic [2:1][5:0]               ox;
    logic [3:0]                    os3, oz3;
    logic [3:0][9:0]               om3;
    logic [3:0][8:0]               oe3;
    logic [3:0][15:0]              od4;
    assign o_cx    = cx[jq[jp[0][QN_LG-1:0]]];
    assign o_e4    = o_cx.e4;
    assign o_port  = P_W'(o_row >> YR_W);
    assign o_r     = o_row[YR_W-1:0];
    assign o_first = o_r == '0 && o_word == '0;
    assign o_end   = o_e4 ? o_word == 6'd47 : o_word == 6'd31 || o_word == 6'd47;
    always_comb begin
        o_ready = &is_att;                              // every port has come to this job
        for (int p = 0; p < NP; p++)
            if (o_first && int'(o_port) == p && (o_e4 ? pg_busy[p][wp[p]] : pg_busy[p] != '0)) o_ready = 1'b0;
    end
    assign o_go = o_valid && o_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ov <= '0;
        else        ov <= {ov[3:1], o_go};
    always_ff @(posedge clk) begin
        ot[1].e4   <= o_e4;
        ot[1].page <= o_e4 ? wp[o_port] : o_word[5];
        ot[1].row  <= o_r;
        ot[1].grp  <= o_e4 ? o_word[5:3] : o_word[4:2];
        ot[1].lane <= o_e4 ? {o_word[2:0], 2'b00} : {o_word[1:0], 3'b000};
        ot[1].done <= o_end;
        ot[1].full <= o_end && (&o_r || 7'(o_row) == o_cx.row1);
        op[1]      <= o_port;
        od[1]      <= o_data;
        ox[1]      <= o_cx.rexp;
        for (int i = 2; i <= 4; i++) begin
            ot[i] <= ot[i-1];
            op[i] <= op[i-1];
        end
        od[2] <= od[1];
        ox[2] <= ox[1];
        for (int i = 0; i < 4; i++) begin
            os3[i] <= od[2][i][15];
            oz3[i] <= od[2][i][14:7] == '0;
            oe3[i] <= {1'b0, od[2][i][14:7]} - 9'd127 + 9'(signed'(ox[2]));
            om3[i] <= {1'b1, od[2][i][6:0], 2'b00};
            od4[i] <= round_code(os3[i], oz3[i], signed'(oe3[i]), om3[i], ot[3].e4);
        end
    end

    // ------------------------------------------------------------ sums: one number per port and cycle
    logic [NP-1:0]                 y_go, y_first, y_page_end, w_done, w_full, w_page;
    logic [NP-1:0][YR_W-1:0]       w_row;
    for (genvar p = 0; p < NP; p++) begin : py
        ctx_t                      c;
        logic                      have, row_last, word_end;
        logic [7:0]                k;                   // number inside the word, in bytes of E4M3 or pairs of BF16
        logic [4:1]                v;
        tag_t [4:1]                t;
        logic [3:1]                s;
        logic [2:1][5:0]           x;
        logic [51:0]               a1, a2;
        logic [55:0]               g1;                  // a1 in seven groups of eight
        logic [2:0]                n2;                  // leading zeros of the sum: whole groups of 8, the rest
        logic                      z2, z3;
        logic [8:0]                e3;
        logic [9:0]                m3;
        logic [15:0]               d4;
        assign c             = cx[jq[jp[p][QN_LG-1:0]]];
        assign have          = jp[p] != jw;
        assign is_att[p]     = have && c.att;
        assign k             = c.e4 ? y_out[p][7:0] : {1'b0, y_out[p][6:0]};
        assign y_first[p]    = y_row[p] == '0 && k == '0;
        assign y_ready[p]    = have && !c.att && !(y_first[p] && pg_busy[p][wp[p]]);
        assign y_go[p]       = y_valid[p] && y_ready[p];
        assign row_last      = &y_row[p];
        assign word_end      = &(k | (c.e4 ? 8'h00 : 8'h80) | (c.shr == 2'd0 ? 8'h00 : c.shr == 2'd1 ? (c.e4 ? 8'h80 : 8'h40) : (c.e4 ? 8'hC0 : 8'h60)));
        assign y_page_end[p] = y_go[p] && word_end && row_last;
        assign g1            = {a1, 4'd0};
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) v <= '0;
            else        v <= {v[3:1], y_go[p]};
        always_ff @(posedge clk) begin
            t[1].e4   <= c.e4;
            t[1].page <= wp[p];
            t[1].row  <= y_row[p];
            t[1].grp  <= c.e4 ? k[7:5] : k[6:4];
            t[1].lane <= c.e4 ? k[4:0] : {k[3:0], 1'b0};
            // rows that share a word: the last one completes it, the first one gives it its name
            t[1].done <= word_end && (y_row[p] | ~YR_W'((1 << c.shr) - 1)) == '1;
            t[1].full <= word_end && row_last;
            for (int i = 2; i <= 4; i++) t[i] <= t[i-1];
            // 1: sign and amount
            s[1] <= y_data[p][51];
            a1   <= y_data[p][51] ? ~y_data[p] + 1'b1 : y_data[p];
            x[1] <= c.rexp;
            // 2: leading zeros in groups of eight
            s[2] <= s[1];
            x[2] <= x[1];
            z2   <= a1 == '0;
            n2   <= '0;
            a2   <= a1;
            for (int i = 0; i <= 6; i++)
                if (g1[55 - 8*i -: 8] != '0) begin
                    n2 <= 3'(i);
                    a2 <= a1 << (8 * i);
                    break;
                end
            // 3: the rest; ten bits, the last one stands for all below
            s[3] <= s[2];
            z3   <= z2;
            for (int i = 0; i < 8; i++)
                if (a2[51-i]) begin
                    m3 <= {a2[51-i -: 9], |(a2 << (i + 9))};
                    e3 <= 9'(signed'(x[2])) + 9'(51 - 18 - i) - {3'b0, n2, 3'b0};
                    break;
                end
            // 4: rounded
            d4 <= round_code(s[3], z3, signed'(e3), m3, t[3].e4);
        end

        // ------------------------------------------------ RAM of the port
        logic                      from_o;
        tag_t                      w;
        assign from_o = ov[4] && int'(op[4]) == p;
        assign w      = from_o ? ot[4] : t[4];
        assign m_wa[p] = {w.page, w.row, w.grp};
        always_comb
            for (int i = 0; i < 32; i++) begin
                if (from_o) begin
                    m_we[p][i] = w.e4 ? i[4:2] == w.lane[4:2] : i[4:3] == w.lane[4:3];
                    m_wd[p][i] = w.e4 ? od4[i[1:0]][7:0] : i[0] ? od4[i[2:1]][15:8] : od4[i[2:1]][7:0];
                end else begin
                    m_we[p][i] = v[4] && (w.e4 ? 5'(i) == w.lane : i[4:1] == w.lane[4:1]);
                    m_wd[p][i] = !w.e4 && i[0] ? d4[15:8] : d4[7:0];
                end
            end
        assign w_done[p] = (from_o || v[4]) && w.done;
        assign w_full[p] = (from_o || v[4]) && w.full;
        assign w_page[p] = w.page;
        assign w_row[p]  = w.row & ~YR_W'((1 << cx[pg_slot[p][w.page]].shr) - 1);
    end

    // ------------------------------------------------------------ which word may go: a walk over the words that wait, eight at a time
    typedef struct packed {
        logic [ID_W-1:0]          id;
        logic [QN_LG-1:0]         slot;
        logic [1:0]               shr;
        logic                     oth;                  // copy for the other die
        logic                     more;                 // the other copy follows
        logic                     hf;                   // half of the target
        logic [2:0]               ngrp;                 // last group of 32 bytes that holds numbers
    } cand_t;
    localparam int NG = 2 * ROWS / 8, G_W = $clog2(NG);
    logic [2*ROWS-1:0]             waiting;             // pend as one row of bits
    logic [NG-1:0]                 any;
    logic [G_W-1:0]                cg, g_next;
    logic                          g_any, hold, take;
    logic [7:0]                    cb;
    logic [2:0]                    cbit;
    logic [ID_W-1:0]               t_id;
    logic                          v1, v2, v3, v4;
    cand_t                         c1, c2, c3, c4;
    logic [R_W:0]                  ma2;
    logic [15:0]                   mb2;
    logic [R_W+16:0]               mp3;
    logic [A_W-1:0]                b2, b3, a4;
    ctx_t                          tc;
    logic [R_W-1:0]                t_row;
    logic [8:0]                    t_w;
    logic                          t_die;
    logic [P_W-1:0]                t_p;
    always_comb begin
        for (int g = 0; g < NG; g++) any[g] = waiting[8 * g +: 8] != '0;
        g_next = cg;
        g_any  = 1'b0;
        for (int i = NG; i > 0; i--)
            if (any[G_W'(int'(cg) + i)]) begin
                g_next = G_W'(int'(cg) + i);
                g_any  = 1'b1;
            end
        cbit = '0;
        for (int i = 7; i >= 0; i--) if (cb[i]) cbit = 3'(i);
    end
    assign waiting = pend;
    assign t_id  = {cg, cbit};
    assign take  = cb != '0 && !hold;
    // what the word is: page -> record -> rule of its addresses
    assign t_row = t_id[R_W-1:0];
    assign t_p   = P_W'(t_row >> YR_W);
    assign tc    = cx[pg_slot[t_p][t_id[R_W]]];
    assign t_w   = pg_w[t_p][t_id[R_W]];
    assign t_die = tc.att || tc.own || DIE_LG == 0 ? die : t_row[R_W-1];

    function automatic logic [R_W:0] line_of(input logic [R_W-1:0] r, input logic own, input logic d);     // place of row r among the lines of its set (own: of two sets)
        logic [R_W:0] l;
        l = (R_W+1)'({r >> (HALF_LG + 2), r[1:0]});
        if (own && DIE_LG != 0) begin
            l = (R_W+1)'({r[R_W-2:0] >> (HALF_LG + 2), r[1:0]});
            l[R_W-HALF_LG-1] = d;
            l[R_W-HALF_LG]   = r[R_W-1];
        end
        return l;
    endfunction

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cg <= '0;
            cb <= '0;
            {v1, v2, v3, v4} <= '0;
        end else begin
            if (cb == '0 || (take && (cb & (cb - 1'b1)) == '0)) begin       // this group is through
                cg <= g_next;
                cb <= '0;
                if (g_any && !(take && g_next == cg)) cb <= waiting[{g_next, 3'b000} +: 8];
            end else if (take) cb[cbit] <= 1'b0;
            if (!hold) begin
                v1 <= take;
                v2 <= v1;
                v3 <= v2;
                v4 <= v3;
            end
        end
    always_ff @(posedge clk) if (!hold) begin
        c1.id   <= t_id;
        c1.slot <= pg_slot[t_p][t_id[R_W]];
        c1.shr  <= tc.shr;
        c1.oth  <= DIE_LG != 0 && (tc.both ? second[t_id[R_W]][t_row] : t_die != die);
        c1.more <= DIE_LG != 0 && tc.both && !second[t_id[R_W]][t_row];
        c1.hf   <= HALF_LG != 0 && (tc.att ? half : t_row[2]);
        c1.ngrp <= !tc.att ? 3'd7 : tc.e4 ? 3'd5 : t_w[0] ? 3'd3 : 3'd7;
        ma2     <= tc.att ? (R_W+1)'(t_row) : line_of(t_row, tc.own, die);
        mb2     <= tc.step;
        b2      <= tc.dest + A_W'({t_w, 2'b00});
        c2      <= c1;
        mp3     <= ma2 * mb2;
        b3      <= b2;
        c3      <= c2;
        a4      <= b3 + A_W'(mp3);
        c4      <= c3;
    end

    // ------------------------------------------------------------ c4: port of the word, is a place free?
    logic [3:0]                    prt;
    logic [4:0]                    idx;
    logic [24:0]                   wrd;
    logic [31:0]                   busy;                // our place at every port of this die is in use
    logic [31:0][QN_LG-1:0]        own_slot;
    logic [3:0]                    fbusy;               // our places for words to the other die
    logic [3:0][QN_LG-1:0]         far_slot;
    logic [1:0]                    fi;
    logic                          ok, grant, back, rd_free, rd_act;
    logic [3:0]                    p3;
    assign p3 = port_of(a4[A_W-1:6], PORT_LG);
    always_ff @(posedge clk) if (!hold) begin
        prt <= p3;
        idx <= {c3.hf, p3};
        wrd <= {21'(a4[A_W-1:6] >> PORT_LG), a4[5:2]};
    end
    always_comb begin
        fi = '0;
        for (int i = 3; i >= 0; i--) if (!fbusy[i]) fi = 2'(i);
    end
    assign ok         = c4.oth ? fbusy != '1 : !busy[idx];
    assign hold       = v4 && ok && !rd_free;
    assign grant      = v4 && ok && rd_free;
    assign back       = v4 && !ok;
    assign wait_place = back;

    // ------------------------------------------------------------ reads a word out of the RAM into the register towards the network
    logic                          rq_v, rq_zero, rq_last, rd_final;
    logic [2:0]                    rg, rq_g, rd_ngrp;
    logic [ID_W-1:0]               rd_id;
    logic [1:0]                    rd_shr;
    logic [P_W-1:0]                rd_p, rq_p;
    logic [YR_W-1:0]               rd_r;
    logic [2047:0]                 md;
    logic [67:0]                   mh;
    logic [3:0]                    px;                  // column of the port, 0 ..
    logic [16:0]                   py_mask;
    assign rd_free = !rd_act && !rq_v && (!mi_valid || mi_ready);
    assign rd_p    = P_W'(rd_id[R_W-1:0] >> YR_W);
    assign rd_r    = rd_id[YR_W-1:0];
    assign px      = prt & 4'((1 << COL_LG) - 1);
    assign py_mask = 17'd1 << (HALF_LG != 0 && idx[4] ? (int'(prt) >> COL_LG != 0 ? 5'(FAR1) : 5'(NEAR1)) : (int'(prt) >> COL_LG != 0 ? 5'(FAR0) : 5'(NEAR0)));
    always_comb begin
        m_re = '0;
        for (int p = 0; p < NP; p++) m_re[p] = rd_act && int'(rd_p) == p;
        unique case (rd_shr)                            // rows that share a word stand side by side in it
            2'd0:    m_ra = {rd_id[R_W], rd_r, rg};
            2'd1:    m_ra = {rd_id[R_W], rd_r | YR_W'(rg[2]), 1'b0, rg[1:0]};
            default: m_ra = {rd_id[R_W], rd_r | YR_W'(rg[2:1]), 2'b00, rg[0]};
        endcase
    end
    assign mi_d = {mh, md};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rd_act   <= 1'b0;
            rq_v     <= 1'b0;
            mi_valid <= 1'b0;
        end else begin
            if (grant)                    rd_act <= 1'b1;
            else if (rd_act && rg == 3'd7) rd_act <= 1'b0;
            rq_v <= rd_act;
            if (rq_v && rq_last) mi_valid <= 1'b1;
            else if (mi_ready)   mi_valid <= 1'b0;
        end
    always_ff @(posedge clk) begin
        if (grant) begin
            rd_id    <= c4.id;
            rd_shr   <= c4.shr;
            rd_ngrp  <= c4.ngrp;
            rd_final <= !c4.more;
            rg       <= '0;
            mh       <= {c4.oth ? {2'b00, tile, fi} : {4'd0, tile}, 4'(KIND_HWR), wrd, 1'b0, c4.oth, py_mask, 10'd2 << px};
        end else if (rd_act) rg <= rg + 1'b1;
        rq_g    <= rg;
        rq_zero <= rg > rd_ngrp;
        rq_last <= rg == 3'd7;
        rq_p    <= rd_p;
        if (rq_v) md[{rq_g, 8'd0} +: 256] <= rq_zero ? '0 : m_rd[rq_p];
    end

    // ------------------------------------------------------------ books of the pages
    logic [NP-1:0][1:0]            p_start, p_done, p_read;
    logic                          rd_end;
    assign rd_end = rd_act && rg == 3'd7 && rd_final;
    always_comb
        for (int p = 0; p < NP; p++)
            for (int h = 0; h < 2; h++) begin
                p_start[p][h] = (y_go[p] && y_first[p] && wp[p] == 1'(h)) || (o_go && o_first && int'(o_port) == p && (!o_e4 || wp[p] == 1'(h)));
                p_done[p][h]  = w_done[p] && w_page[p] == 1'(h);
                p_read[p][h]  = rd_end && int'(rd_p) == p && rd_id[R_W] == 1'(h);
            end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pg_busy <= '0;
            pg_full <= '0;
            pg_n    <= '0;
            wp      <= '0;
            jp      <= '0;
            pend    <= '0;
            second  <= '0;
        end else begin
            for (int p = 0; p < NP; p++) begin
                if ((y_go[p] && y_last[p]) || (o_go && o_last)) jp[p] <= jp[p] + 1'b1;
                if (y_page_end[p] || (o_go && o_e4 && o_end && int'(o_port) == p && (&o_r || 7'(o_row) == o_cx.row1))) wp[p] <= !wp[p];
                for (int h = 0; h < 2; h++) begin
                    if (p_start[p][h]) pg_busy[p][h] <= 1'b1;
                    else if (pg_full[p][h] && pg_n[p][h] == '0) pg_busy[p][h] <= 1'b0;
                    if (w_full[p] && w_page[p] == 1'(h)) pg_full[p][h] <= 1'b1;
                    else if (pg_n[p][h] == '0) pg_full[p][h] <= 1'b0;
                    pg_n[p][h] <= pg_n[p][h] + (YR_W+1)'(p_done[p][h]) - (YR_W+1)'(p_read[p][h]);
                end
                if (w_done[p]) pend[w_page[p]][R_W'(p * NR) | R_W'(w_row[p])] <= 1'b1;
            end
            if (take)                     pend[t_id[R_W]][t_row] <= 1'b0;
            if (back || (grant && c4.more)) pend[c4.id[R_W]][c4.id[R_W-1:0]] <= 1'b1;
            if (grant)                    second[c4.id[R_W]][c4.id[R_W-1:0]] <= c4.more;
        end
    always_ff @(posedge clk)
        for (int p = 0; p < NP; p++)
            for (int h = 0; h < 2; h++)
                if (p_start[p][h]) begin
                    pg_slot[p][h] <= jq[jp[p][QN_LG-1:0]];
                    pg_w[p][h]    <= cx[jq[jp[p][QN_LG-1:0]]].att ? 9'(!o_e4 && h == 1) : cx[jq[jp[p][QN_LG-1:0]]].e4 ? 9'(y_out[p][15:8]) : y_out[p][15:7];
                end

    // ------------------------------------------------------------ places that come back, end of a record
    logic                          ak_v;
    logic [QN_LG-1:0]              ak_slot;
    logic [NQ-1:0][NW_W-1:0]       left;                // words without an ACK
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            busy      <= '0;
            fbusy     <= '0;
            ak_v      <= 1'b0;
            end_valid <= 1'b0;
            bad_ack   <= 1'b0;
        end else begin
            if (ack_own) busy[ack_port] <= 1'b0;
            if (ack_far) fbusy[ack_i]   <= 1'b0;
            if (grant && !c4.oth) busy[idx] <= 1'b1;
            if (grant && c4.oth)  fbusy[fi] <= 1'b1;
            ak_v      <= (ack_own && busy[ack_port]) || (ack_far && fbusy[ack_i]);
            bad_ack   <= (ack_own && !busy[ack_port]) || (ack_far && !fbusy[ack_i]);
            end_valid <= ak_v && left[ak_slot] == NW_W'(1);
        end
    always_ff @(posedge clk) begin
        if (grant && !c4.oth) own_slot[idx] <= c4.slot;
        if (grant && c4.oth)  far_slot[fi]  <= c4.slot;
        ak_slot  <= ack_own ? own_slot[ack_port] : far_slot[ack_i];
        end_slot <= ak_slot;
        if (ak_v)      left[ak_slot]  <= left[ak_slot] - 1'b1;
        if (ctx_valid) left[ctx_slot] <= ctx.words;
    end

`ifndef SYNTHESIS
    logic armed;                                        // assertions count from the first reset on, not on the random values before it
    /* verilator lint_off SYNCASYNCNET */               // assertions read the reset
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    a_hold: assert property (@(posedge clk) disable iff (!rst_n || !armed) mi_valid && !mi_ready |=> mi_valid && $stable(mi_d));
    a_jobs: assert property (@(posedge clk) disable iff (!rst_n || !armed) go_valid |-> (jw - jp[0]) != (QN_LG+1)'(NQ));
    a_one:  assert property (@(posedge clk) disable iff (!rst_n || !armed) !(ack_own && ack_far));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
