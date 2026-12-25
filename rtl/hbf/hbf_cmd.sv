// hbf_cmd: the only one that talks to the core dies of a channel.
//
//   reads (block of the host) -> look-up in hbf_blk, MR_LAT cycles ---------> |      |
//   programs, erases (physical rows) --------------------------> 2 places -> | pick | -> nc_*
//   hbf_boot (physical rows) ----------------------------------/             |      |
//
// hbf_boot has everything for itself while own = 1. While own = 0 its programs, erases and data go in wherever the write
// path leaves a cycle free, on planes that the write path has left to it; it cannot read then. A beat counts only with
// bi_ready, and the program may be sent only when the last beat has been taken (while own = 1: together with it).
//
// Reads go first, but at most W_WAIT of them while a program or an erase waits. A read is at the pins
// 3 + MR_LAT cycles after it was taken, a program or an erase 2; nd_* and ni_* pass through one register, so the last
// data of a page are there before its program. Every sense is reported to the read counters in hbf_blk.
// The data for the core dies are one bus: a beat of the write path or of hbf_boot goes to one channel, or the same to both.
//
// Rules for the three users: commands of a plane come from one of them at a time (wr_busy and rd_lat of the
// read path); SENSE, PROG and ERASE only while np_idle_o of the plane is high. `own` changes only while idle = 1.
// After a reset, data that were asked for before it may still arrive from the core dies: whoever counts them has to wait.
`default_nettype none
module hbf_cmd
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes, plane p on core-die channel p[0]
    parameter int BLK_LG = 10,                  // pages of a block
    parameter int LB_W   = 6,                   // 2**LB_W blocks of a plane that the host sees
    parameter int W_WAIT = 16,                  // reads that may overtake a program or an erase
    parameter int MR_LAT = 2                    // cycles from mp_valid to mr_phys, with all registers on the way
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire                             own,        // 1: nobody but hbf_boot
    output logic                            idle,       // no command is under way in here

    // read path (nc_* and nd_* of hbf_rd_core); rows as the host sees them
    input  wire  [1:0]                      rc_valid,
    output logic [1:0]                      rc_ready,
    input  wire  [1:0][2:0]                 rc_op,
    input  wire  [1:0][PL_LG-1:0]           rc_plane,
    input  wire  [1:0][PAGE_W-PL_LG-1:0]    rc_row,
    input  wire  [1:0][2:0]                 rc_lvl,
    input  wire  [1:0]                      rd_valid,
    input  wire  [1:0][PL_LG-1:0]           rd_plane,
    input  wire  [1:0][4:0]                 rd_beat,
    input  wire  [1:0]                      rd_free,
    // write path; physical rows. The last wi_* beat of a page may come together with its program
    input  wire  [1:0]                      wc_valid,
    output logic [1:0]                      wc_ready,
    input  wire  [1:0][2:0]                 wc_op,
    input  wire  [1:0][PL_LG-1:0]           wc_plane,
    input  wire  [1:0][PB_W+BLK_LG-1:0]     wc_row,
    input  wire  [1:0]                      wi_valid,
    input  wire  [1:0][PL_LG-1:0]           wi_plane,
    input  wire  [1:0][4:0]                 wi_beat,
    input  wire  [2*CW_W-1:0]               wi_data,
    // hbf_boot; physical rows
    input  wire  [1:0]                      bc_valid,
    output logic [1:0]                      bc_ready,
    input  wire  [1:0][2:0]                 bc_op,
    input  wire  [1:0][PL_LG-1:0]           bc_plane,
    input  wire  [1:0][PB_W+BLK_LG-1:0]     bc_row,
    input  wire  [1:0][2:0]                 bc_lvl,
    input  wire  [1:0]                      bd_valid,
    input  wire  [1:0][PL_LG-1:0]           bd_plane,
    input  wire  [1:0][4:0]                 bd_beat,
    input  wire  [1:0]                      bd_free,
    input  wire  [1:0]                      bi_valid,
    output logic [1:0]                      bi_ready,   // always 1 while own = 1; both sides are the same
    input  wire  [1:0][PL_LG-1:0]           bi_plane,
    input  wire  [1:0][4:0]                 bi_beat,
    input  wire  [2*CW_W-1:0]               bi_data,

    // hbf_blk: where is this page? The answer comes exactly MR_LAT cycles later
    output logic [1:0]                      mp_valid,
    output logic [1:0][LB_W+PL_LG-1:0]      mp_block,   // {block of the plane, plane}
    output logic [1:0][BLK_LG-1:0]          mp_page,
    input  wire  [1:0][PB_W-1:0]            mr_phys,
    // hbf_blk: one more read of this block
    output logic [1:0]                      ev_valid,
    input  wire  [1:0]                      ev_ready,
    output logic [1:0][LB_W+PL_LG-1:0]      ev_block,
    output logic [1:0][PB_W-1:0]            ev_phys,

    // core dies
    output logic [1:0]                      nc_valid,
    input  wire  [1:0]                      nc_ready,
    output logic [1:0][2:0]                 nc_op,
    output logic [1:0][PL_LG-1:0]           nc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     nc_row,
    output logic [1:0][2:0]                 nc_lvl,
    output logic [1:0]                      nd_valid,
    output logic [1:0][PL_LG-1:0]           nd_plane,
    output logic [1:0][4:0]                 nd_beat,
    output logic [1:0]                      nd_free,
    output logic [1:0]                      ni_valid,
    output logic [1:0][PL_LG-1:0]           ni_plane,
    output logic [1:0][4:0]                 ni_beat,
    output logic [2*CW_W-1:0]               ni_data,
    // np_idle of the core dies, and what everybody else has to look at instead: low from the cycle after a
    // SENSE, PROG or ERASE was taken here until the plane is really done with it
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    output logic [(1<<PL_LG)-1:0]           np_idle_o
);
    localparam int NP   = 1 << PL_LG;
    localparam int Q_LG = $clog2(MR_LAT + 3);   // places for reads: one can go in every cycle, MR_LAT + 2 after it was taken
    localparam int W_W  = $clog2(W_WAIT + 1);

    typedef struct packed {                     // a command as the core dies want it
        logic [2:0]             op;
        logic [2:0]             lvl;
        logic [PL_LG-1:0]       plane;
        logic [PB_W-1:0]        phys;
        logic [BLK_LG-1:0]      page;
    } cmd_t;
    typedef struct packed {                     // a read before its look-up
        logic [2:0]             op;
        logic [2:0]             lvl;
        logic [PL_LG-1:0]       plane;
        logic [LB_W-1:0]        blk;
        logic [BLK_LG-1:0]      page;
    } rd_t;

    function automatic logic uses_array(input logic [2:0] op);
        return op == OP_SENSE || op == OP_PROG || op == OP_ERASE;
    endfunction

    logic [NP-1:0]  guard;                      // command taken, plane not seen busy yet
    logic [NP-1:0]  g_set, g_clr;
    logic [1:0]     quiet;                      // channel c has nothing under way

    // the write path goes first with its data
    wire            wi_go = wi_valid != '0 && !own;
    always_ff @(posedge clk) if (wi_go || bi_valid != '0) ni_data <= wi_go ? wi_data : bi_data;

    for (genvar c = 0; c < 2; c++) begin : ch
        // -------------------------------------------------------- reads: look the block up
        rd_t                s, r;
        logic [MR_LAT:0]    v;                  // [0] the look-up starts, [MR_LAT] its answer is here
        logic [Q_LG:0]      held;               // reads in here, up to 2**Q_LG
        logic               q_v, q_take, s_rdy, p_rdy;
        logic [PB_W-1:0]    q_phys;
        cmd_t               q;
        wire                take = rc_valid[c] && rc_ready[c];
        assign rc_ready[c] = !held[Q_LG] && !own;
        assign mp_valid[c] = v[0];
        assign mp_block[c] = {s.blk, s.plane};
        assign mp_page[c]  = s.page;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                v    <= '0;
                held <= '0;
            end else begin
                v <= {v[MR_LAT-1:0], take};
                if (take != q_take) held <= take ? held + 1'b1 : held - 1'b1;
            end
        always_ff @(posedge clk)
            s <= '{op: rc_op[c], lvl: rc_lvl[c], plane: rc_plane[c], blk: rc_row[c][BLK_LG +: LB_W], page: rc_row[c][BLK_LG-1:0]};
        // the command waits in one queue, the answer comes into the other one
        hbf_fifo #(.W($bits(rd_t)), .LG(Q_LG)) u_q (
            .clk, .rst_n, .i_valid(v[0]), .i_ready(s_rdy), .i_data(s), .o_valid(), .o_ready(q_take), .o_data(r));
        hbf_fifo #(.W(PB_W), .LG(Q_LG)) u_p (
            .clk, .rst_n, .i_valid(v[MR_LAT]), .i_ready(p_rdy), .i_data(mr_phys[c]), .o_valid(q_v), .o_ready(q_take), .o_data(q_phys));
        assign q = '{op: r.op, lvl: r.lvl, plane: r.plane, phys: q_phys, page: r.page};

        // -------------------------------------------------------- programs and erases, or hbf_boot
        logic   w_v, w_take, w_rdy, wc_go;
        cmd_t   w, w_in;
        always_comb begin
            wc_go       = wc_valid[c] && !own;
            w_in        = wc_go ? {wc_op[c], 3'd0, wc_plane[c], wc_row[c]} : {bc_op[c], bc_lvl[c], bc_plane[c], bc_row[c]};
            wc_ready[c] = w_rdy && !own;
            bc_ready[c] = w_rdy && !wc_go;
        end
        hbf_fifo #(.W($bits(cmd_t)), .LG(1)) u_w (
            .clk, .rst_n, .i_valid(wc_go || bc_valid[c]), .i_ready(w_rdy), .i_data(w_in),
            .o_valid(w_v), .o_ready(w_take), .o_data(w));

        // -------------------------------------------------------- one command per cycle to the pins
        logic               load;               // the output register takes a new one
        logic               ev_free;
        logic               r_ok;
        logic [W_W-1:0]     passed;             // reads that have overtaken the program at the head
        assign load    = !nc_valid[c] || nc_ready[c];
        assign ev_free = !ev_valid[c] || ev_ready[c];
        assign r_ok    = q_v && (ev_free || q.op != OP_SENSE);
        assign w_take  = load && w_v && (!r_ok || passed == W_W'(W_WAIT));
        assign q_take  = load && r_ok && !w_take;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                nc_valid[c] <= 1'b0;
                ev_valid[c] <= 1'b0;
                passed      <= '0;
            end else begin
                if (load)    nc_valid[c] <= q_take || w_take;
                if (ev_free) ev_valid[c] <= q_take && q.op == OP_SENSE;
                if (w_take)             passed <= '0;
                else if (q_take && w_v) passed <= passed + 1'b1;
            end
        always_ff @(posedge clk) begin
            if (load) {nc_op[c], nc_lvl[c], nc_plane[c], nc_row[c]} <= w_take ? w : q;
            if (ev_free) begin
                ev_block[c] <= {r.blk, r.plane};
                ev_phys[c]  <= q.phys;
            end
        end

        // -------------------------------------------------------- data, one register
        assign bi_ready[c] = !wi_go;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                nd_valid[c] <= 1'b0;
                ni_valid[c] <= 1'b0;
            end else begin
                nd_valid[c] <= own ? bd_valid[c] : rd_valid[c];
                ni_valid[c] <= wi_go ? wi_valid[c] : bi_valid[c];
            end
        always_ff @(posedge clk) begin
            {nd_plane[c], nd_beat[c], nd_free[c]} <= own ? {bd_plane[c], bd_beat[c], bd_free[c]} : {rd_plane[c], rd_beat[c], rd_free[c]};
            {ni_plane[c], ni_beat[c]} <= wi_go ? {wi_plane[c], wi_beat[c]} : {bi_plane[c], bi_beat[c]};
        end

        assign quiet[c] = held == '0 && !w_v && !nc_valid[c] && !ev_valid[c] && !nd_valid[c] && !ni_valid[c];

`ifndef SYNTHESIS
        // verilator lint_off SYNCASYNCNET
        always @(posedge clk) if (rst_n) begin
            q_full:  assert ((!v[0] || s_rdy) && (!v[MR_LAT] || p_rdy));
            rc_side: assert (!rc_valid[c] || own || rc_plane[c][0] == 1'(c)) else $error("read of plane %0d on channel %0d", rc_plane[c], c);
            rc_busy: assert (!take || !uses_array(rc_op[c]) || np_idle_o[rc_plane[c]]) else $error("read command for busy plane %0d", rc_plane[c]);
            w_busy:  assert (!((wc_go || bc_valid[c]) && w_rdy && uses_array(w_in.op)) || np_idle_o[w_in.plane])
                         else $error("command %0d for busy plane %0d", w_in.op, w_in.plane);
            b_read:  assert (own || !(bd_valid[c] || (bc_valid[c] && !(bc_op[c] inside {OP_PROG, OP_ERASE})))) else $error("hbf_boot reads while the channel runs");
        end
        // verilator lint_on SYNCASYNCNET
`endif
    end

    // ------------------------------------------------------------ planes that are about to be busy
    // A plane is idle when a command for it is taken, so the first low of np_idle after that is its own.
    // OP_RESET ends whatever was on the way to the planes of its channel.
    always_comb begin
        g_set = '0;
        g_clr = ~np_idle;
        for (int c = 0; c < 2; c++) begin
            if (rc_valid[c] && rc_ready[c] && uses_array(rc_op[c])) g_set[rc_plane[c]] = 1'b1;
            if (wc_valid[c] && wc_ready[c] && uses_array(wc_op[c])) g_set[wc_plane[c]] = 1'b1;
            if (bc_valid[c] && bc_ready[c] && uses_array(bc_op[c])) g_set[bc_plane[c]] = 1'b1;
            if (nc_valid[c] && nc_op[c] == OP_RESET)
                for (int p = c; p < NP; p += 2) g_clr[p] = 1'b1;
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) guard <= '0;
        else        guard <= g_set | (guard & ~g_clr);
    assign np_idle_o = np_idle & ~guard;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) idle <= 1'b0;
        else        idle <= &quiet && guard == '0;
endmodule
`default_nettype wire
