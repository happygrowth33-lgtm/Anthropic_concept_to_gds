// hbf_rd_dir: directory of a quarter of the planes, those with plane[1:0] = g.
//
// One hbf_rd_plane per plane keeps the state. In here are
//   - the way of a question to its plane and of the answer back, and the order in which ports
//     wait for a place in a plane,
//   - three independent pickers, round robin over the planes, that offer pages to the units
//     of the channel: for the look-up of the block, for a sense, for the way out of the I/O latch,
//   - what the ports have to know about the page buffers.
`default_nettype none
module hbf_rd_dir
    import hbf_pkg::*;
#(
    parameter int PL_LG  = 7,                   // planes of the channel
    parameter int BLK_LG = 10,                  // pages of a plane that are erased together
    parameter int CNT_W  = 8,                   // commands per page, more have to wait
    parameter bit NP_Q   = 1,                   // np_idle, np_data, wr_busy through a register in here (0: in the layout they come out of one)
    parameter bit LAT_Q  = 1                    // rd_lat, rd_pend out of a register (0: straight from the planes, in the layout they meet
                                                // registers on the way; rd_lat must not reach the pins of the core later than a sense)
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         cfg_retry_host,
    input  wire  [2:0]                  cfg_max_lvl,
    input  wire                         cfg_gather,     // regular reads wait for go_all
    input  wire                         go_all,
    output logic                        any_held,
    output logic                        ev_batch,       // a batch read came in

    // questions and invalidations
    input  wire                         l1_valid,
    input  wire                         l1_inv,
    input  wire                         l1_blk,         // the invalidation is for every page of the block of l1_page
    input  wire  [3:0]                  lr_void,        // ports whose questions do not count, they will come again
    input  wire  [1:0]                  l1_port,
    input  wire  [PAGE_W-3:0]           l1_page,        // {row, plane in the group}
    input  wire  [2:0]                  l1_stage,
    input  wire                         l1_batch,
    output logic                        la_valid,
    output logic                        la_ok,
    output logic                        la_e,
    output logic [1:0]                  la_port,

    // beat read from a page buffer: what is known about the page, one cycle later
    input  wire                         g1_valid,
    input  wire  [PL_LG-2:0]            g1_b,           // {plane in the group, entry}
    input  wire                         g1_last,
    output logic [6:0]                  g2_info,        // {stage, over, err, dead}, see bd_* of hbf_rd_port

    // state of the planes
    input  wire  [(1<<(PL_LG-2))-1:0]   np_idle,        // array idle, sense latch empty
    input  wire  [(1<<(PL_LG-2))-1:0]   np_data,        // a sensed page in the I/O latch
    input  wire  [(1<<(PL_LG-2))-1:0]   wr_busy,        // belongs to the write path
    output logic [(1<<(PL_LG-2))-1:0]   rd_pend,        // reads want something from the array
    output logic [(1<<(PL_LG-2))-1:0]   rd_lat,         // reads use the array or a latch

    // look-up of the block
    output logic                        ck_valid,
    output logic [PL_LG-2:0]            ck_b,
    output logic [PAGE_W-PL_LG-1:0]     ck_row,
    input  wire                         ck_take,
    input  wire                         kr_valid,
    input  wire  [PL_LG-2:0]            kr_b,
    input  wire                         kr_retired,
    input  wire                         kr_over,
    input  wire                         kr_blank,
    input  wire                         kr_pend,
    input  wire                         kr_part,
    // sense
    output logic                        sn_valid,
    output logic [PL_LG-2:0]            sn_b,
    output logic [PAGE_W-PL_LG-1:0]     sn_row,
    output logic [2:0]                  sn_lvl,
    input  wire                         sn_take,
    // way out of the latch
    output logic                        xf_valid,
    output logic [PL_LG-2:0]            xf_b,
    output logic [PAGE_W-PL_LG-1:0]     xf_row,
    output logic [2:0]                  xf_lvl,
    input  wire                         xf_take,
    // a pair of beats is being written into the page buffer
    input  wire                         fe_valid,
    input  wire  [PL_LG-2:0]            fe_b,
    input  wire                         fe_last,        // the last pair of its page
    input  wire                         fe_bad,         // something uncorrectable so far
    input  wire                         fe_copy,        // from an unfinished write; these come between the others
    input  wire                         dd_valid,       // uncorrectable at the last stage,
    input  wire                         dd_retire,      // and the block is given up for it
    input  wire  [PL_LG-2:0]            dd_b,

    // state of the buffers for the ports
    output logic [(1<<(PL_LG-1))-1:0]   pgo             // the whole page is there, or none is wanted
);
    localparam int LP_LG = PL_LG - 2;
    localparam int NP    = 1 << LP_LG;          // planes in here
    localparam int NB    = 2 * NP;              // page buffers
    localparam int ROW_W = PAGE_W - PL_LG;
    typedef logic [LP_LG-1:0] lp_t;
    typedef logic [LP_LG:0]   b_t;

    // ------------------------------------------------------------ the planes
    // second cycle of a question
    logic                   l2_valid, l2_inv, l2_batch, l2_twin, ask, queued;
    logic [1:0]             l2_port;
    logic [ROW_W-1:0]       l2_row;
    logic [2:0]             l2_stage;
    lp_t                    x;
    logic [NP-1:0]          sel;                // x, one bit per plane
    logic [NP-1:0]          a_hit, a_yes, a_room, a_e, hld, pend, lat;
    logic [NP-1:0]          ck_rq, sn_rq, xf_rq, ck_e, sn_e, xf_e, ck_go, sn_go, xf_go;
    logic [NB-1:0]          over, bad, dead;
    logic [NB-1:0][ROW_W-1:0] row;
    logic [NB-1:0][2:0]     lvl;
    logic [NB-1:0][1:0]     err;
    logic [NB-1:0]          done;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            l2_valid <= 1'b0;
            l2_inv   <= 1'b0;
        end else begin
            l2_valid <= l1_valid;
            l2_inv   <= l1_inv;
        end
    always_ff @(posedge clk) begin
        l2_port  <= l1_port;
        l2_row   <= l1_page[PAGE_W-3:LP_LG];
        l2_stage <= l1_stage;
        l2_batch <= l1_batch;
        l2_twin  <= l1_page[PAGE_W-3:LP_LG+BLK_LG] == l2_row[ROW_W-1:BLK_LG]
                 && (l1_page[LP_LG +: BLK_LG] == l2_row[BLK_LG-1:0] || l1_blk);
        x        <= l1_page[LP_LG-1:0];
        for (int p = 0; p < NP; p++) sel[p] <= l1_page[LP_LG-1:0] == lp_t'(p);
    end
    assign ask = l2_valid && !lr_void[l2_port];
    always_comb begin
        done = '0;
        done[g1_b] = g1_valid && g1_last;
    end
    for (genvar p = 0; p < NP; p++) begin : pl
        hbf_rd_plane #(.ROW_W(ROW_W), .BLK_LG(BLK_LG), .CNT_W(CNT_W), .NP_Q(NP_Q)) u_plane (
            .clk, .rst_n, .cfg_retry_host, .cfg_max_lvl, .cfg_gather, .go_all,
            .n_row(l1_page[PAGE_W-3:LP_LG]), .n_blk(l1_blk), .n_stage(l1_stage),
            .q_ask(ask && sel[p]), .q_inv(l2_inv && sel[p]), .q_twin(l2_twin), .q_row(l2_row), .q_stage(l2_stage),
            .q_batch(l2_batch), .q_queued(queued), .a_hit(a_hit[p]), .a_yes(a_yes[p]), .a_room(a_room[p]), .a_e(a_e[p]),
            .done(done[2*p +: 2]),
            .np_idle(np_idle[p]), .np_data(np_data[p]), .wr_busy(wr_busy[p]), .rd_pend(pend[p]), .rd_lat(lat[p]),
            .ck_rq(ck_rq[p]), .sn_rq(sn_rq[p]), .xf_rq(xf_rq[p]), .ck_e(ck_e[p]), .sn_e(sn_e[p]), .xf_e(xf_e[p]),
            .ck_ld(ck_go[p]), .sn_ld(sn_go[p]), .xf_ld(xf_go[p]),
            .kr_valid(kr_valid && kr_b[LP_LG:1] == lp_t'(p)), .kr_e(kr_b[0]), .kr_retired, .kr_over, .kr_blank, .kr_pend, .kr_part,
            .fe_valid(fe_valid && fe_b[LP_LG:1] == lp_t'(p)), .fe_e(fe_b[0]), .fe_last, .fe_bad,
            .dd_valid(dd_valid && dd_retire && dd_b[LP_LG:1] == lp_t'(p)), .dd_e(dd_b[0]),
            .full(pgo[2*p +: 2]), .held_any(hld[p]), .row(row[2*p +: 2]), .lvl(lvl[2*p +: 2]), .over(over[2*p +: 2]),
            .err(err[2*p +: 2]), .bad(bad[2*p +: 2]), .dead(dead[2*p +: 2]));
    end

    // ------------------------------------------------------------ answers
    // Ports wait for a place in a plane in the order in which they asked.
    logic                   hit, ok, e;
    logic [3:0]             w_v;                // ports whose question was refused,
    logic [3:0][LP_LG-1:0]  w_x;                // for this plane,
    logic [3:0][3:0]        w_old;              // [q][p]: q has been waiting longer than p
    assign hit = |(sel & a_hit);
    assign ok  = |(sel & a_yes) || (|(sel & a_room) && !queued);
    assign e   = |(sel & a_e);
    always_comb begin
        queued = 1'b0;
        for (int q = 0; q < 4; q++)
            queued |= 2'(q) != l2_port && w_v[q] && w_x[q] == x && (!w_v[l2_port] || w_old[q][l2_port]);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            la_valid <= 1'b0;
            ev_batch <= 1'b0;
            w_v      <= '0;
            w_old    <= '0;
        end else begin
            la_valid <= ask;
            ev_batch <= ask && ok && l2_batch;
            if (ask && ok) w_v[l2_port] <= 1'b0;
            else if (ask && !hit && !w_v[l2_port]) begin
                w_v[l2_port]   <= 1'b1;
                w_old[l2_port] <= '0;
                for (int q = 0; q < 4; q++) if (2'(q) != l2_port) w_old[q][l2_port] <= w_v[q];
            end
        end
    always_ff @(posedge clk) begin
        la_ok   <= ok;
        la_e    <= e;
        la_port <= l2_port;
        if (ask && !w_v[l2_port]) w_x[l2_port] <= x;
    end

    // ------------------------------------------------------------ pickers
    // What is offered stays in its buffer until it has been taken, so row and stage need no copy. The number of the
    // buffer comes out of a register, also behind the queue: row and stage leave for a way of more than a millimetre.
    // Pages leave the latches in the order in which they came from the array; a plane has one
    // latch, so there is room for all of them in the queue.
    lp_t    ck_p, sn_p, xf_p;
    logic   ck_any, sn_any, xf_ld, xf_rdy, ck_ld, sn_ld, xq_v, xf_free;
    b_t     xq_b;
    hbf_rr #(.N(NP)) u_ck (.clk, .rst_n, .req(ck_rq), .any(ck_any), .idx(ck_p), .done(ck_ld), .done_idx(ck_p));
    hbf_rr #(.N(NP)) u_sn (.clk, .rst_n, .req(sn_rq), .any(sn_any), .idx(sn_p), .done(sn_ld), .done_idx(sn_p));
    hbf_rr #(.N(NP)) u_xf (.clk, .rst_n, .req(xf_rq), .any(xf_ld), .idx(xf_p), .done(xf_ld), .done_idx(xf_p));
    hbf_fifo #(.W(LP_LG+1), .LG(LP_LG)) u_xq (
        .clk, .rst_n, .i_valid(xf_ld && (xq_v || !xf_free)), .i_ready(xf_rdy), .i_data({xf_p, xf_e[xf_p]}),
        .o_valid(xq_v), .o_ready(xf_free), .o_data(xq_b));
    assign xf_free = !xf_valid || xf_take;
    assign ck_ld = ck_any && !ck_valid;
    assign sn_ld = sn_any && !sn_valid;
    always_comb
        for (int p = 0; p < NP; p++) begin
            ck_go[p] = ck_ld && ck_p == lp_t'(p);
            sn_go[p] = sn_ld && sn_p == lp_t'(p);
            xf_go[p] = xf_ld && xf_p == lp_t'(p);
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ck_valid <= 1'b0;
            sn_valid <= 1'b0;
            xf_valid <= 1'b0;
        end else begin
            xf_valid <= !xf_free || xq_v || xf_ld;
            ck_valid <= ck_ld || (ck_valid && !ck_take);
            sn_valid <= sn_ld || (sn_valid && !sn_take);
        end
    always_ff @(posedge clk) begin
        if (ck_ld) ck_b <= {ck_p, ck_e[ck_p]};
        if (sn_ld) sn_b <= {sn_p, sn_e[sn_p]};
        if (xf_free) xf_b <= xq_v ? xq_b : {xf_p, xf_e[xf_p]};
    end
    assign ck_row = row[ck_b];
    assign sn_row = row[sn_b];
    assign sn_lvl = lvl[sn_b];
    assign xf_row = row[xf_b];
    assign xf_lvl = lvl[xf_b];

    // ------------------------------------------------------------ what the others see
    // A page is judged as a whole, whoever repeats a failed read, so it is shown when all of it has arrived. The code notices
    // 7 wrong cells in a word, always; with more it takes one word in about 47,600 for another code word. A page that was read
    // at a wrong level is full of such words. So if one word fails below the last stage none of them counts, in front of it or
    // behind it, and the next stage brings all of them again.
    always_ff @(posedge clk)
        g2_info <= {lvl[g1_b], over[g1_b], err[g1_b], lvl[g1_b] < cfg_max_lvl ? bad[g1_b] : dead[g1_b]};

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            any_held <= 1'b0;
        end else begin
            any_held <= |hld;
        end
    if (LAT_Q) begin : lat_q
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {rd_pend, rd_lat} <= '0;
            else        {rd_pend, rd_lat} <= {pend, lat};
    end else begin : lat_now
        assign {rd_pend, rd_lat} = {pend, lat};
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_there: assert property (@(posedge clk) disable iff (!rst_n) g1_valid |-> pgo[g1_b])
        else $error("a beat was read from a buffer without data");
    a_queue: assert property (@(posedge clk) disable iff (!rst_n) xf_ld |-> xf_rdy);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
