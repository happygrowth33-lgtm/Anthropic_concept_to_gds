// eng_adapter_rec: the records of the controller for one expert engine: 4 layers, 4 copies, 1 set of constants wait here until their counter is there.
//
//   layer      -> ly_* of the engine as soon as the wait holds, all links are up and at most three others are in work; so its pages are asked for while the
//                 layers before it still run. It is over when its choices are in, the engine has said layer_done and all sums are stored. Layers end in order.
//   copy       -> command for the DMA of its channel; over when the DMA has answered, also when pages were lost (soc.md: repeating the step is the answer)
//   constants  -> one of two sets. They reach the engine only while no layer is in work, and stand still for CFG_WAIT cycles before the next layer goes in.
//
// A finished record goes to the queue of the ADD packets. Pages asked for while a link is not up yet would never come and the engine would stand still for ever:
// that is why layers and copies wait for the links here, and tell the controller when it takes too long.
`default_nettype none
module eng_adapter_rec import eng_pkg::*, eng_adapter_pkg::*, soc_rec_pkg::*; #(
    parameter int NCH      = 16,
    parameter int HA_W     = 20,
    parameter int CFG_WAIT = 64                 // cycles that constants need to every place where they count
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // records from the network
    input  wire                 i_valid,
    input  wire  [2:0]          i_queue,
    input  wire  [511:0]        i_d,
    output logic [2:0]          back,           // pulse: a record has left queue 0, 1, 2
    output logic                er_full,        // a record without a place
    output logic                er_const,       // constants or a layer that this engine cannot do
    // counters
    output logic [2:0][5:0]     w_cnt,
    input  wire  [2:0][15:0]    w_now,
    // settings
    input  wire  [2:0]          hold,
    input  wire  [NCH-1:0]      links,          // 1: up
    input  wire                 tick,           // every 1,024 cycles
    input  wire  [15:0]         link_wait,      // ticks until an event; 0: never
    // engine
    output const_t              cfg,
    input  wire                 eng_idle,       // no page is on its way for a layer that is over
    output logic                ly_valid,
    input  wire                 ly_ready,
    output logic [PG_W-1:0]     ly_page,
    output logic [HM_W-1:0]     ly_res,
    input  wire                 layer_done,
    // the layer whose choices come next
    output logic                cho_on,
    output logic [7:0]          cho_lasts,
    input  wire                 cho_done,
    input  wire  [TOK_W:0]      cho_due,
    // the oldest one
    output logic                sum_on,
    output logic [TOK_W:0]      sum_due,
    output logic [30:0]         sum_base,
    output logic [15:0]         sum_sstep, sum_kstep,
    input  wire                 sum_idle,
    output logic                sum_next,
    output logic [25:0]         label_o,        // {step, layer} of the oldest one, for events
    output logic [7:0]          label_tag,
    output logic                busy,
    // DMA of the channels
    output logic [NCH-1:0]      cp_valid,
    input  wire  [NCH-1:0]      cp_ready,
    output logic [75:0]         cp_d,           // {tag, window, list, write, page, lane, word, count}
    input  wire  [NCH-1:0]      dn_valid,
    input  wire  [NCH-1:0][7:0] dn_tag,
    input  wire  [NCH-1:0][3:0] dn_err,
    output logic [NCH-1:0]      cp_open,        // a copy of this adapter is under way there
    output logic                er_refused, er_copy,
    // what is over
    output logic                add_valid,
    input  wire                 add_ready,
    output add_t                add,
    // a record waits for a link
    output logic                lev_valid,
    input  wire                 lev_ready,
    output lev_t                lev,
    output logic [15:0]         state           // for the register
);
    localparam int C_LG = $clog2(NCH);
    // ------------------------------------------------------------ fields
    layer_t            d_l, l;
    copy_t             d_c, c;
    conrec_t           d_k, k;
    add_t              d_a;
    always_comb begin
        d_a = '{cnt: i_d[R_ENG_LAYER_ADD_CNT_LSB +: 6], val: i_d[R_ENG_LAYER_ADD_VAL_LSB +: 8], other: i_d[R_ENG_LAYER_ADD_FAR_LSB +: 2],
                xm: i_d[R_ENG_LAYER_ADD_XM_LSB +: 10], ym: i_d[R_ENG_LAYER_ADD_YM_LSB +: 17]};       // at the same bits in all records
        d_l = '{set: i_d[R_ENG_LAYER_SET_LSB], tag: i_d[R_ENG_LAYER_TAG_LSB +: 8], w_cnt: i_d[R_ENG_LAYER_WAIT_CNT_LSB +: 6], w_val: i_d[R_ENG_LAYER_WAIT_VAL_LSB +: 16], add: d_a,
                page: i_d[R_ENG_LAYER_PAGE_LSB +: PG_W], res: i_d[R_ENG_LAYER_RES_LSB +: HM_W], layer: i_d[R_ENG_LAYER_LAYER_LSB +: 10], step: i_d[R_ENG_LAYER_STEP_LSB +: 16],
                sbase: i_d[R_ENG_LAYER_SBASE_LSB +: 31], sstep: i_d[R_ENG_LAYER_SSTEP_LSB +: 16], kstep: i_d[R_ENG_LAYER_KSTEP_LSB +: 16], lasts: i_d[R_ENG_LAYER_LASTS_LSB +: 8]};
        d_c = '{tag: i_d[R_ENG_COPY_TAG_LSB +: 8], w_cnt: i_d[R_ENG_COPY_WAIT_CNT_LSB +: 6], w_val: i_d[R_ENG_COPY_WAIT_VAL_LSB +: 16], add: d_a,
                win: i_d[5], write: i_d[R_ENG_COPY_WRITE_LSB], list: i_d[R_ENG_COPY_LIST_LSB], page: i_d[R_ENG_COPY_PAGE_LSB +: PG_W], lane: i_d[R_ENG_COPY_LANE_LSB +: 2], channel: i_d[R_ENG_COPY_CHANNEL_LSB +: 4],
                word: i_d[R_ENG_COPY_LIST_LSB] ? i_d[R_ENG_COPY_ITEMS_LSB +: 25] : i_d[R_ENG_COPY_WORD_LSB +: 25], count: i_d[R_ENG_COPY_COUNT_LSB +: 16]};
        d_k = '{tag: i_d[R_ENG_CONST_TAG_LSB +: 8], w_cnt: i_d[R_ENG_CONST_WAIT_CNT_LSB +: 6], w_val: i_d[R_ENG_CONST_WAIT_VAL_LSB +: 16], add: d_a, set: i_d[R_ENG_CONST_SET_LSB], bad: 1'b0, c: '0};
        d_k.c.nf     = i_d[R_ENG_CONST_NF_LSB +: E_W+1];
        d_k.c.nr     = i_d[R_ENG_CONST_NR_LSB +: E_W+1];
        d_k.c.first  = i_d[R_ENG_CONST_FIRST_LSB +: G_W];
        d_k.c.ktop   = i_d[R_ENG_CONST_KTOP_LSB +: K_W];
        d_k.c.s32    = i_d[R_ENG_CONST_S32_LSB];
        d_k.c.grps   = i_d[R_ENG_CONST_GRPS_LSB +: R_ENG_CONST_GRPS_W];
        d_k.c.units  = i_d[R_ENG_CONST_UNITS_LSB +: R_ENG_CONST_UNITS_W];
        d_k.c.pad    = i_d[R_ENG_CONST_PAD_LSB +: R_ENG_CONST_PAD_W];
        d_k.c.pages  = i_d[R_ENG_CONST_PAGES_LSB +: R_ENG_CONST_PAGES_W];
        {d_k.c.exp_d, d_k.c.exp_o, d_k.c.exp_i} = i_d[R_ENG_CONST_EXP_LSB +: R_ENG_CONST_EXP_W];
        d_k.c.ring   = i_d[R_ENG_CONST_RING_LSB +: R_ENG_CONST_RING_W];
        d_k.c.rwords = i_d[R_ENG_CONST_RWORDS_LSB +: HM_W];
        d_k.c.rdown  = i_d[R_ENG_CONST_RDOWN_LSB +: HM_W];
        d_k.c.qmask  = i_d[R_ENG_CONST_QMASK_LSB +: R_ENG_CONST_QMASK_W];
        d_k.c.smask  = i_d[R_ENG_CONST_SMASK_LSB +: R_ENG_CONST_SMASK_W];
        d_k.c.lead   = i_d[R_ENG_CONST_LEAD_LSB +: 2];
        d_k.c.ahead  = i_d[442 +: 2];           // proposed: cfg_ahead of the change against a late channel
        d_k.c.qa     = i_d[R_ENG_CONST_QA_LSB +: R_ENG_CONST_QA_W];
        d_k.c.sa     = i_d[R_ENG_CONST_SA_LSB +: R_ENG_CONST_SA_W];
        d_k.bad      = i_d[R_ENG_CONST_DIGITS_LSB] || i_d[R_ENG_CONST_JOINED_LSB] || i_d[R_ENG_CONST_NOGATE_LSB] || i_d[R_ENG_CONST_SINGLE_LSB] || i_d[R_ENG_CONST_TABLE_LSB]
                       || i_d[R_ENG_CONST_WDIG_LSB] || i_d[R_ENG_CONST_NF_LSB + E_W+1 +: R_ENG_CONST_NF_W-E_W-1] != '0 || i_d[R_ENG_CONST_NR_LSB + E_W+1 +: R_ENG_CONST_NR_W-E_W-1] != '0
                       || i_d[R_ENG_CONST_FIRST_LSB + G_W +: R_ENG_CONST_FIRST_W-G_W] != '0 || i_d[R_ENG_CONST_KTOP_LSB + K_W +: R_ENG_CONST_KTOP_W-K_W] != '0
                       || i_d[R_ENG_CONST_RING_LSB +: R_ENG_CONST_RING_W] > 21'(1 << HA_W) || i_d[R_ENG_CONST_NF_LSB +: E_W+1] == '0;
    end

    // ------------------------------------------------------------ queues
    logic [2:0]        q_rdy, q_v, ok, pop, seen;
    logic              up_all;
    eng_fifo #(.W($bits(layer_t)),  .LG(2)) u_l (.clk, .rst_n, .i_valid(i_valid && i_queue == 3'd0), .i_ready(q_rdy[0]), .i_data(d_l), .o_valid(q_v[0]), .o_ready(pop[0]), .o_data(l));
    eng_fifo #(.W($bits(copy_t)),   .LG(2)) u_c (.clk, .rst_n, .i_valid(i_valid && i_queue == 3'd1), .i_ready(q_rdy[1]), .i_data(d_c), .o_valid(q_v[1]), .o_ready(pop[1]), .o_data(c));
    eng_fifo #(.W($bits(conrec_t)), .LG(1)) u_k (.clk, .rst_n, .i_valid(i_valid && i_queue == 3'd2), .i_ready(q_rdy[2]), .i_data(d_k), .o_valid(q_v[2]), .o_ready(pop[2]), .o_data(k));
    assign w_cnt = {k.w_cnt, c.w_cnt, l.w_cnt};
    logic [2:0][15:0]  w_val, miss;
    assign w_val = {k.w_val, c.w_val, l.w_val};
    for (genvar q = 0; q < 3; q++) begin : g_miss
        assign miss[q] = w_now[q] - w_val[q];
    end
    // The answer is a cycle old. Counters only grow, so it stays right; after a pop it belongs to another record and does not count.
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            seen    <= '0;
            ok      <= '0;
            back    <= '0;
            up_all  <= 1'b0;
            er_full <= 1'b0;
        end else begin
            for (int q = 0; q < 3; q++) begin
                seen[q] <= q_v[q] && !pop[q];
                ok[q]   <= q_v[q] && !pop[q] && seen[q] && !miss[q][15] && !hold[q];
            end
            back    <= pop;
            up_all  <= links == '1;
            er_full <= i_valid && !(i_queue == 3'd0 && q_rdy[0] || i_queue == 3'd1 && q_rdy[1] || i_queue == 3'd2 && q_rdy[2]);
        end

    // ------------------------------------------------------------ constants
    const_t            set0, set1;
    logic              act;                     // the set that the engine has
    logic [$clog2(CFG_WAIT+1)-1:0] still;       // cycles until it may work with them
    logic [2:0]        n;                       // layers in work
    logic              turn, put;               // the other set; new constants
    localparam const_t START = '{nf: (E_W+1)'(1), qmask: {8'd2, 8'd1}, smask: {4'd2, 4'd1}, ring: 21'(1 << HA_W), grps: {6'd1, 6'd1}, units: {7'd1, 7'd1}, default: '0};
    assign put  = ok[2] && q_v[2] && (n == '0 && eng_idle || k.set != act) && !ly_valid && room_k;
    assign turn = ok[0] && q_v[0] && l.set != act && n == '0 && eng_idle && !ly_valid && !put;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            set0     <= START;
            set1     <= START;
            cfg      <= START;
            act      <= 1'b0;
            still    <= '0;
            er_const <= 1'b0;
        end else begin
            if (put && !k.set) set0 <= k.c;
            if (put && k.set)  set1 <= k.c;
            if (turn) act <= l.set;
            cfg   <= act ? set1 : set0;
            still <= put || turn ? ($clog2(CFG_WAIT+1))'(CFG_WAIT) : still - ($clog2(CFG_WAIT+1))'(still != '0);
            er_const <= put && k.bad || i_valid && i_queue == 3'd0 && (i_d[R_ENG_LAYER_ABASE_LSB +: R_ENG_LAYER_ABASE_W] != '0 || i_d[R_ENG_LAYER_CLIMG_LSB +: 32] != '0);
        end

    // ------------------------------------------------------------ layers in work: xs the oldest, xc the one whose choices come, xw the next free place
    typedef struct packed {
        logic [7:0]          tag;
        add_t                add;
        logic [25:0]         label_v;
        logic [30:0]         sbase;
        logic [15:0]         sstep, kstep;
        logic [7:0]          lasts;
    } work_t;
    work_t [3:0]       w;
    logic [3:0]        whole;                   // the choices are complete
    logic [3:0][TOK_W:0] due;
    logic [1:0]        xs, xc, xw;
    logic [2:0]        nc, ld;                  // layers whose choices are not complete; layer_done that no layer has used yet
    logic              start, over, room_l, room_k;
    logic [1:0]        settle;                  // the answers of the sums still belong to the layer before
    assign start     = ok[0] && q_v[0] && up_all && l.set == act && still == '0 && !n[2] && !ly_valid && !put;
    assign over      = sum_on && sum_idle && ld != '0 && settle == '0 && room_l;
    assign cho_on    = nc != '0;
    assign cho_lasts = w[xc].lasts;
    assign sum_on    = n != '0 && whole[xs];
    assign sum_due   = due[xs];
    assign sum_base  = w[xs].sbase;
    assign sum_sstep = w[xs].sstep;
    assign sum_kstep = w[xs].kstep;
    assign sum_next  = over;
    assign label_o   = w[xs].label_v;
    assign label_tag = w[xs].tag;
    assign busy      = n != '0;
    assign pop       = {put, cp_go, start};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {xs, xc, xw} <= '0;
            {n, nc, ld}  <= '0;
            whole        <= '0;
            settle       <= '0;
            ly_valid     <= 1'b0;
        end else begin
            if (start) begin
                xw       <= xw + 1'b1;
                ly_valid <= 1'b1;
            end else if (ly_ready) ly_valid <= 1'b0;
            if (cho_done) begin
                xc        <= xc + 1'b1;
                whole[xc] <= 1'b1;
            end
            if (over) begin
                xs        <= xs + 1'b1;
                whole[xs] <= 1'b0;
            end
            n      <= n + 3'(start) - 3'(over);
            nc     <= nc + 3'(start) - 3'(cho_done);
            ld     <= ld + 3'(layer_done) - 3'(over);
            settle <= over || cho_done ? 2'd3 : settle - 2'(settle != '0);
        end
    always_ff @(posedge clk) begin
        if (start) begin
            ly_page <= l.page;
            ly_res  <= l.res;
            w[xw]   <= '{tag: l.tag, add: l.add, label_v: {l.step, l.layer}, sbase: l.sbase, sstep: l.sstep, kstep: l.kstep, lasts: l.lasts};
        end
        if (cho_done) due[xc] <= cho_due;
    end

    // ------------------------------------------------------------ copies under way
    typedef struct packed {
        logic [C_LG-1:0]     channel;
        add_t                add;
    } way_t;
    way_t [3:0]        y;
    logic [3:0]        y_v, y_done, hit, bad_p, bad_r;          // context in use; answered; answers of this cycle
    logic              cp_go, cp_any, cp_free, room_y;
    logic [1:0]        yi, yo;                  // free context; answered one
    logic [C_LG-1:0]   cp_ch;
    assign cp_any   = cp_valid != '0;
    assign cp_free  = y_v != '1;
    assign cp_go    = ok[1] && q_v[1] && up_all && cp_free && !cp_any;
    always_comb begin
        yi = '0;
        yo = '0;
        for (int i = 3; i >= 0; i--) begin
            if (!y_v[i])   yi = 2'(i);
            if (y_done[i]) yo = 2'(i);
            hit[i]   = y_v[i] && !y_done[i] && dn_valid[y[i].channel] && dn_tag[y[i].channel] == {4'hE, 4'(i)};
            bad_p[i] = hit[i] && dn_err[y[i].channel] != '0 && dn_err[y[i].channel] != 4'd2;
            bad_r[i] = hit[i] && dn_err[y[i].channel] == 4'd2;
        end
        cp_open = '0;
        for (int i = 0; i < 4; i++) if (y_v[i] && !y_done[i]) cp_open[y[i].channel] = 1'b1;
    end
    assign cp_ch = C_LG'(c.channel);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cp_valid   <= '0;
            y_v        <= '0;
            y_done     <= '0;
            er_refused <= 1'b0;
            er_copy    <= 1'b0;
        end else begin
            cp_valid <= cp_valid & ~cp_ready;
            if (cp_go) begin
                cp_valid[cp_ch] <= 1'b1;
                y_v[yi]         <= 1'b1;
            end
            y_done <= y_done | hit;
            if (y_done != '0 && room_y) begin
                y_v[yo]    <= 1'b0;
                y_done[yo] <= 1'b0;
            end
            er_refused <= bad_r != '0;
            er_copy    <= bad_p != '0;
        end
    always_ff @(posedge clk) if (cp_go) begin
        cp_d  <= {4'hE, 2'b00, yi, c.win, c.list, c.write, c.page, c.lane, c.word, c.count};
        y[yi] <= '{channel: cp_ch, add: c.add};
    end

    // ------------------------------------------------------------ what is over: the layer first, constants, copies
    logic              f_rdy;
    add_t              f_d;
    assign room_l = f_rdy;
    assign room_k = f_rdy && !(sum_on && sum_idle && ld != '0 && settle == '0);
    assign room_y = f_rdy && !over && !put;
    assign f_d    = over ? w[xs].add : put ? k.add : y[yo].add;
    eng_fifo #(.W($bits(add_t)), .LG(2)) u_a (.clk, .rst_n, .i_valid(over || put || y_done != '0), .i_ready(f_rdy), .i_data(f_d), .o_valid(add_valid), .o_ready(add_ready), .o_data(add));

    // ------------------------------------------------------------ a record that waits for a link
    logic [1:0]        lw, told, want;          // [0] layers, [1] copies
    logic [1:0][15:0]  t;
    logic [C_LG-1:0]   down;
    assign lw = ok[1:0] & {2{!up_all}};
    always_comb begin
        down = '0;
        for (int i = NCH-1; i >= 0; i--) if (!links[i]) down = C_LG'(i);
    end
    assign lev_valid = want != '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            t    <= '0;
            told <= '0;
            want <= '0;
        end else begin
            for (int q = 0; q < 2; q++) begin
                if (pop[q])                           told[q] <= 1'b0;
                if (!lw[q])                           t[q] <= '0;
                else if (tick)                        t[q] <= t[q] + 16'(t[q] != '1);
                if (lw[q] && !told[q] && link_wait != '0 && t[q] >= link_wait) begin
                    told[q] <= 1'b1;
                    want[q] <= 1'b1;
                end
            end
            if (lev_ready && want[0])      want[0] <= 1'b0;
            else if (lev_ready && want[1]) want[1] <= 1'b0;
        end
    lev_t [1:0]        lv;
    always_ff @(posedge clk) begin
        if (!want[0]) lv[0] <= '{copy: 1'b0, tag: l.tag, channel: 4'(down), layer: l.layer, step: l.step};
        if (!want[1]) lv[1] <= '{copy: 1'b1, tag: c.tag, channel: 4'(down), layer: '0, step: '0};
    end
    assign lev   = want[0] ? lv[0] : lv[1];
    assign state = {2'd0, up_all, act, y_v, q_v, 1'b0, 1'b0, n};
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_ly:    assert property (@(posedge clk) disable iff (!rst_n) ly_valid && !ly_ready |=> ly_valid && $stable({ly_page, ly_res}));
    a_cp:    assert property (@(posedge clk) disable iff (!rst_n) cp_valid != '0 && (cp_valid & cp_ready) == '0 |=> $stable({cp_valid, cp_d}));
    a_still: assert property (@(posedge clk) disable iff (!rst_n) n != '0 && $past(n) != '0 |-> $stable(cfg)) else $error("eng_adapter_rec: constants change under a layer");
    a_done:  assert property (@(posedge clk) disable iff (!rst_n) layer_done |-> ld < n) else $error("eng_adapter_rec: layer_done without a layer");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
