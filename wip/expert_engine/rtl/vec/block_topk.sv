// block_topk: the best K blocks of a query token, best first, from the scores of the index.
//
// score(block) = largest of the products of 16 index heads with the 4 pooled keys of a block.
// The scoring rows deliver exact sums; every port takes one head per beat, 8 blocks x 4 windows
// wide, 8 heads after another. All maxima are taken on the exact sums, the winner is rounded
// to FP16. Key of a block = {score as a sorting code, block number}, compared as one number,
// so of two equal scores the later block wins.
//
//   sums --> max of 4 windows --> max of 8 heads --> FP16 --> queue --+--> max --> sorted list
//   (port 0, port 1)                                                  |
//
// The first block and the q_local blocks that end with the query's own one always come in: their
// score code is replaced by 0xffff. Blocks behind the query's own one are ignored.
//
// The list stands in a chain of short rows of cells, in falling order. A new key moves the smaller
// ones of a row down by one; what falls out at the end goes to the next row a cycle later. So a
// key meets one short row per cycle, however long the list is. While the list of one query leaves,
// row by row from the first cell, the next one builds up below it in the cells that get free.
`default_nettype none
module block_topk #(
    parameter int K     = 128,                  // length of the list, a power of two, 16 or more
    parameter int PORTS = 2,
    parameter int HPP   = 8,                    // heads per port, a power of two
    parameter int IW    = 58,
    parameter int FR    = 20,
    parameter int BN_W  = 16,
    parameter int LEN_W = 5,                    // tokens of a block: 1 .. 2**(LEN_W-1)
    parameter int TAG_W = 8,
    parameter int Q_LG  = 5,                    // codes of a port on their way
    localparam int BLK  = HPP,                  // blocks per beat: as many beats in as codes out
    localparam int WIN  = 4                     // pooled keys per block
) (
    input  wire                                 clk,
    input  wire                                 rst_n,
    input  wire  signed [5:0]                   cfg_exp_i,  // constant: sums count times 2**cfg_exp_i
    // one entry per query token, in the order of the scores
    input  wire                                 q_valid,
    output logic                                q_ready,
    input  wire  [TAG_W-1:0]                    q_tag,
    input  wire  [BN_W-1:0]                     q_block,    // block of the query token
    input  wire  [LEN_W-1:0]                    q_len,      // tokens of that block up to the query token
    input  wire  [$clog2(K)-1:0]                q_local,    // blocks to include at the end
    // scores; blocks 0 .. q_block, filled up to a multiple of BLK
    input  wire  [PORTS-1:0]                    s_valid,
    output logic [PORTS-1:0]                    s_ready,
    input  wire  [PORTS-1:0][BLK-1:0][WIN-1:0][IW-1:0] s_data,
    // selected blocks
    output logic                                b_valid,
    input  wire                                 b_ready,
    output logic [TAG_W-1:0]                    b_tag,
    output logic [15:0]                         b_score,
    output logic [BN_W-1:0]                     b_block,
    output logic [LEN_W-1:0]                    b_len,      // tokens to attend to
    output logic                                b_last
);
    localparam int B_LG  = $clog2(BLK), H_LG = $clog2(HPP), K_LG = $clog2(K);
    localparam int KEY_W = 16 + BN_W;
    typedef logic signed [IW-1:0] sum_t;
    function automatic sum_t larger(input sum_t a, b);
        return a > b ? a : b;
    endfunction

    // ----------------------------------------------------------------- maxima
    logic [PORTS-1:0]       c_valid;
    logic [PORTS-1:0][15:0] c_code;
    logic                   c_take;
    for (genvar p = 0; p < PORTS; p++) begin : lane
        logic                   take, load, out_v;
        logic [3:1]             v, first, last;
        logic [H_LG-1:0]        head;
        logic [BLK-1:0][1:0][IW-1:0] m1;
        logic [BLK-1:0][IW-1:0] m2, m3, m4;     // windows, heads, blocks on their way out
        logic [B_LG:0]          left;
        logic [4:1]             w;
        logic [15:0]            code;
        assign take = s_valid[p] && s_ready[p];
        assign load = v[3] && last[3];
        assign out_v = left != '0;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                v    <= '0;
                head <= '0;
                left <= '0;
                w    <= '0;
            end else begin
                v <= {v[2:1], take};
                if (take) head <= head == H_LG'(HPP-1) ? '0 : head + 1'b1;
                if (load) left <= (B_LG+1)'(BLK);
                else if (out_v) left <= left - 1'b1;
                w <= {w[3:1], out_v};
            end
        always_ff @(posedge clk) begin
            first <= {first[2:1], head == '0};
            last  <= {last[2:1], head == H_LG'(HPP-1)};
            for (int b = 0; b < BLK; b++) begin
                m1[b][0] <= larger(s_data[p][b][0], s_data[p][b][1]);
                m1[b][1] <= larger(s_data[p][b][2], s_data[p][b][3]);
                m2[b]    <= larger(m1[b][0], m1[b][1]);
                if (v[2]) m3[b] <= first[2] ? m2[b] : larger(m2[b], m3[b]);
            end
            if (load) m4 <= m3;
            else      m4 <= m4 >> IW;
        end
        vec_score16 #(.IW(IW), .FR(FR)) u_code (.clk, .exp_i(cfg_exp_i), .a(m4[0]), .code);
        // A beat takes one place: eight beats in, eight blocks out.
        vec_queue #(.W(16), .LG(Q_LG)) u_q (.clk, .rst_n, .room(s_ready[p]), .take, .put(w[4]), .d(code),
                                            .valid(c_valid[p]), .ready(c_take), .q(c_code[p]));
    end

    // ------------------------------------------------------- key of the next block
    typedef struct packed {
        logic [TAG_W-1:0] tag;
        logic [BN_W-1:0]  own;
        logic [LEN_W-1:0] len;
    } query_t;
    query_t                 qu, x_qu, n_qu, o_qu;   // counting, at the list, list being built, list leaving
    logic                   run;
    logic [BN_W-1:0]        blk;
    logic [BN_W:0]          gap;                // own - blk; top bit: behind the query's block
    logic [K_LG-1:0]        n_local;
    logic                   at_end, x_v, x_use, x_last, x_go;
    logic [KEY_W-1:0]       x_key;
    logic [15:0]            best;
    logic                   forced;
    always_comb begin
        best = c_code[0];
        for (int p = 1; p < PORTS; p++) if (c_code[p] > best) best = c_code[p];
    end
    assign forced  = blk == '0 || gap < (BN_W+1)'(n_local);
    assign at_end  = blk[BN_W-1:B_LG] == qu.own[BN_W-1:B_LG] && blk[B_LG-1:0] == '1;
    assign c_take  = run && c_valid == '1 && (!x_v || x_go);
    assign q_ready = !run;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            run <= 1'b0;
            x_v <= 1'b0;
        end else begin
            if (!run) run <= q_valid;
            else if (c_take && at_end) run <= 1'b0;
            if (!x_v || x_go) x_v <= c_take;
        end
    always_ff @(posedge clk) begin
        if (q_valid && q_ready) begin
            qu      <= '{tag: q_tag, own: q_block, len: q_len};
            n_local <= q_local;
            blk     <= '0;
            gap     <= {1'b0, q_block};
        end else if (c_take) begin
            blk     <= blk + 1'b1;
            gap     <= gap - 1'b1;
        end
        if (c_take) begin
            x_key  <= {forced ? 16'hffff : best, blk};
            x_use  <= !gap[BN_W];
            x_last <= at_end;
            x_qu   <= qu;
        end
    end

    // ------------------------------------------------------------- when a key may come in
    // The finished list keeps its places until it leaves. The new one takes only places that are
    // free already: during that time not more keys come than have left ("lead" is the difference).
    localparam int CELLS = 16;                      // of a row
    localparam int ROWS  = K / CELLS;
    logic [K_LG:0]           n_new, n_old, gone, lead;  // keys of the new list, of the finished one still here and gone
    logic                    busy, room, pop, ins, flip;
    logic                    done;                  // all blocks of a query are in, its list waits to leave
    assign busy = n_old != '0;
    assign pop  = busy && room;
    assign flip = done && !busy;
    assign x_go = x_v && !done && (!busy || pop || lead != '0);
    assign ins  = x_go && x_use;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            n_new <= '0;
            n_old <= '0;
            done  <= 1'b0;
        end else begin
            n_new <= flip ? '0 : n_new + (K_LG+1)'(ins && !n_new[K_LG]);
            n_old <= flip ? n_new : n_old - (K_LG+1)'(pop);
            if (flip) done <= 1'b0;
            else if (x_go && x_last) done <= 1'b1;
        end
    always_ff @(posedge clk) begin
        gone <= flip ? '0 : gone + (K_LG+1)'(pop);
        lead <= flip ? '0 : lead + (K_LG+1)'(pop) - (K_LG+1)'(ins);
        if (x_go) n_qu <= x_qu;
        if (flip) o_qu <= n_qu;
    end

    // ------------------------------------------------------------------ sorted list
    logic [ROWS:0]              kv, kf;             // a key, the end of a list: on their way from row to row
    logic [ROWS:0][KEY_W-1:0]   kk;
    logic [ROWS-1:0]            rp;                 // the first key of this row leaves
    logic [ROWS-1:0][KEY_W-1:0] top;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            kv[0] <= 1'b0;
            kf[0] <= 1'b0;
            rp    <= '0;
        end else begin
            kv[0] <= ins;
            kf[0] <= flip;
            for (int r = 0; r < ROWS; r++) rp[r] <= pop && gone >> $clog2(CELLS) == (K_LG+1)'(r);
        end
    always_ff @(posedge clk) kk[0] <= x_key;

    for (genvar r = 0; r < ROWS; r++) begin : row
        logic [CELLS-1:0]            cv, co;        // cell in use; its key belongs to the list that leaves
        logic [CELLS-1:0][KEY_W-1:0] ck;
        logic [CELLS:0]              above;         // the new key goes to this cell or a higher one
        assign above[CELLS] = 1'b1;
        assign top[r]       = ck[0];
        for (genvar i = 0; i < CELLS; i++) begin : cell_i
            logic up, down, put;
            assign above[i] = !co[i] && (!cv[i] || kk[r] > ck[i]);
            assign up   = rp[r] && !(kv[r] && above[i+1]);
            if (i == 0) begin : first
                assign put  = kv[r] && (rp[r] ? above[1] : above[0]);
                assign down = 1'b0;
            end else begin : inner
                assign put  = kv[r] && (rp[r] ? above[i+1] && !above[i] : above[i] && !above[i-1]);
                assign down = kv[r] && !rp[r] && above[i-1];
            end
            always_ff @(posedge clk or negedge rst_n)
                if (!rst_n) begin
                    cv[i] <= 1'b0;
                    co[i] <= 1'b0;
                end else if (kf[r])
                    co[i] <= cv[i];
                else if (put)
                    {cv[i], co[i]} <= 2'b10;
                else if (up)
                    {cv[i], co[i]} <= i == CELLS-1 ? 2'b00 : {cv[(i+1)%CELLS], co[(i+1)%CELLS]};
                else if (down)
                    {cv[i], co[i]} <= {cv[(i+CELLS-1)%CELLS], co[(i+CELLS-1)%CELLS]};
            always_ff @(posedge clk)
                if (put)       ck[i] <= kk[r];
                else if (up)   ck[i] <= ck[(i+1)%CELLS];
                else if (down) ck[i] <= ck[(i+CELLS-1)%CELLS];
        end
        // A full row hands on its smallest key, or the new one if that is smaller still.
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                kv[r+1] <= 1'b0;
                kf[r+1] <= 1'b0;
            end else begin
                kv[r+1] <= kv[r] && !rp[r] && cv[CELLS-1];
                kf[r+1] <= kf[r];
            end
        always_ff @(posedge clk) kk[r+1] <= above[CELLS-1] ? ck[CELLS-1] : kk[r];
    end

    // A key leaves its row a cycle after "pop" and enters the queue in the cycle behind that.
    logic                    pop1, pop2, last1, last2;
    logic [KEY_W-1:0]        key2;
    logic [LEN_W-1:0]        len2;
    query_t                  qu2;
    assign len2 = key2[BN_W-1:0] == qu2.own ? qu2.len : LEN_W'(1 << (LEN_W-1));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {pop1, pop2} <= '0;
        else        {pop1, pop2} <= {pop, pop1};
    always_ff @(posedge clk) begin
        automatic logic [KEY_W-1:0] key = '0;
        for (int r = 0; r < ROWS; r++) if (rp[r]) key |= top[r];
        key2           <= key;
        qu2            <= o_qu;                     // one cycle old: the next list may have taken over
        {last1, last2} <= {n_old == (K_LG+1)'(1), last1};
    end
    vec_queue #(.W(TAG_W+KEY_W+LEN_W+1), .LG(3)) u_out (.clk, .rst_n, .room, .take(pop), .put(pop2),
        .d({qu2.tag, key2, len2, last2}), .valid(b_valid), .ready(b_ready),
        .q({b_tag, b_score, b_block, b_len, b_last}));

    if (K < 16 || K != 1 << K_LG || HPP < 2 || HPP != 1 << H_LG || 1 << Q_LG < HPP || BN_W <= B_LG) begin : g_size
        $error("size not supported");
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    for (genvar p = 0; p < PORTS; p++) begin : rule
        a_hold: assert property (@(posedge clk) disable iff (!rst_n) s_valid[p] && !s_ready[p] |=> s_valid[p] && $stable(s_data[p]));
        a_load: assert property (@(posedge clk) disable iff (!rst_n) lane[p].load |-> lane[p].left <= 1);
        a_cfg:  assert property (@(posedge clk) disable iff (!rst_n)
            lane[p].head != '0 || lane[p].v != '0 || lane[p].out_v || lane[p].w != '0 |-> $stable(cfg_exp_i));
    end
    for (genvar r = 0; r < ROWS; r++) begin : order
        for (genvar i = 1; i < CELLS; i++) begin : pair
            a_sorted: assert property (@(posedge clk) disable iff (!rst_n)
                row[r].cv[i] |-> row[r].cv[i-1] && row[r].co[i-1] >= row[r].co[i] && (row[r].co[i-1] != row[r].co[i] || row[r].ck[i-1] > row[r].ck[i]));
        end
        a_place: assert property (@(posedge clk) disable iff (!rst_n) kv[r] && !rp[r] && row[r].cv[CELLS-1] |-> row[r].co == '0);
        a_leave: assert property (@(posedge clk) disable iff (!rst_n) rp[r] |-> row[r].co[0]);
        a_gone:  assert property (@(posedge clk) disable iff (!rst_n) kf[r] |-> row[r].co == '0 && !rp[r]);
    end
    a_falling: assert property (@(posedge clk) disable iff (!rst_n) pop2 && pop1 && !last2 |=> key2 < $past(key2));
    a_query: assert property (@(posedge clk) disable iff (!rst_n) q_valid && !q_ready |=> q_valid && $stable({q_tag, q_block, q_len, q_local}));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
