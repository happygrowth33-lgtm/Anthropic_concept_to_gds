// hbf_wr_dir: when hbf_blk says that the old contents of a block are gone, its pages leave the read buffers (ivo_*)
// before anybody gets an answer that follows from it (1.5).
//
//   gone  OPEN, DONE, FAIL or ERFAIL answered with 0x1 or 0x8 (retired); DONE, FAIL or ERFAIL of a page 0 (written anew);
//         ib_* (taken away by a job)
//
// And what hbf_blk_eng relies on: one page per plane is between its OPEN and its end, and what is reported is this page.
//
// Environment: hbf_wr_pln reports a page once, and only one that it has got; hbf_wr_ans is done with a page once, after it
// has its code; cm_* and ib_* stand until they are taken. "All 64 beats are there" (`full`) is open, see `cut` in proofs.py:
// so the interesting case comes after 25 cycles and not after 90, and pages can be complete at any time.
`default_nettype none
module wr_dir_props import hbf_pkg::*, hbf_mgt_pkg::*, hbf_wr_pkg::*; #(
    parameter int PL_LG = 1, parameter int BLK_LG = 1, parameter int LB_W = 1, parameter int UN_LG = 1
) (
    input wire                          clk, rst_n, wa_valid, wa_erase, wb_valid, wb_ready, ib_valid, ib_ready, ivo_valid, ivo_done,
    input wire [3:0]                    wa_status,
    input wire [2:0]                    wb_op,
    input wire [LB_W+PL_LG-1:0]         wb_block, ib_block,
    input wire [BLK_LG-1:0]             wb_page,
    input wire [PAGE_W-1:0]             ivo_page,
    input wire                          cm_valid, cm_take, go_valid, go_erase, rel_valid, rp_valid, un_done, fd_valid,
    input wire cmd_t                    cm,
    input wire [1:0]                    rp_kind,
    input wire [UN_LG-1:0]              go_unit, rp_unit, un_dunit, fd_unit,
    input wire [(1<<UN_LG)-1:0]         dead,
    input wire [(1<<UN_LG)-1:0][1:0]    fc,
    input wire                          acts, own_op
);
    localparam int NU  = 1 << UN_LG;
    localparam int B_W = LB_W + PL_LG;
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    // the block of a page number {block, page, plane}
    wire [B_W-1:0] ivo_b = {ivo_page[PL_LG+BLK_LG +: LB_W], ivo_page[PL_LG-1:0]};

    // ------------------------------------------------------------ environment
    logic [NU-1:0]  at_pln, at_er;                      // hbf_wr_pln has this page; it erases the block before
    logic           cm_q, ib_q;
    cmd_t           cm_was;
    logic [B_W-1:0] ib_was;
    always_ff @(posedge clk) {cm_was, ib_was} <= {cm, ib_block};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {at_pln, at_er, cm_q, ib_q} <= '0;
        else begin
            if (go_valid) {at_pln[go_unit], at_er[go_unit]} <= {1'b1, go_erase};
            if (rp_valid) at_pln[rp_unit] <= 1'b0;
            cm_q <= cm_valid && !cm_take;
            ib_q <= ib_valid && !ib_ready;
        end
    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        if (seen && rst_n) begin
            r_rp: assume (!rp_valid || (at_pln[rp_unit] && rp_kind != 2'd0 && (rp_kind != 2'd3 || at_er[rp_unit])));
            r_un: assume (!un_done || dead[un_dunit]);
            r_fd: assume (!fd_valid || fc[fd_unit] != 2'd0);
            r_cm: assume (!cm_q || (cm_valid && cm == cm_was));
            r_ib: assume (!ib_q || (ib_valid && ib_block == ib_was));
        end
    end

    // ------------------------------------------------------------ what is owed to the read buffers
    logic           asked, owed, ib_out;                // a question is with hbf_blk; its answer says: gone; the pages of ib_block are out
    logic [2:0]     op;
    logic [B_W-1:0] blk;
    logic           p0;
    wire            sent = wb_valid && wb_ready, back = wa_valid && (sent || asked);
    wire [2:0]      op_n = sent ? wb_op : op;
    wire            p0_n = sent ? wb_page == '0 : p0;
    wire            says = back && ((op_n != WB_ASK && wa_status inside {4'h1, 4'h8}) || (op_n inside {WB_DONE, WB_FAIL, WB_ERFAIL} && p0_n));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {asked, owed, ib_out} <= '0;
        else begin
            asked  <= (sent || asked) && !wa_valid;
            owed   <= says || (owed && !(ivo_valid && ivo_done && ivo_b == blk));
            ib_out <= ib_valid && !ib_ready && (ib_out || (ivo_valid && ivo_done && ivo_b == ib_block));
        end
    always_ff @(posedge clk) if (sent) {op, blk, p0} <= {wb_op, wb_block, wb_page == '0};
    always @(posedge clk) if (seen && rst_n) begin
        r_wa: assume (!(wa_valid && wa_erase) || (op_n inside {WB_OPEN, WB_ERFAIL} && p0_n && wa_status == 4'd0));      // a_erase of hbf_blk_eng
    end

    // ------------------------------------------------------------ one page per plane is between its OPEN and its end
    localparam int NP = 1 << PL_LG;
    logic [NP-1:0]                  on_way;
    logic [NP-1:0][LB_W+BLK_LG-1:0] way_pg;             // {block, page}
    logic [BLK_LG-1:0]              pg;                 // page of the last question
    wire [PL_LG-1:0] wpl = wb_block[PL_LG-1:0], pl_n = sent ? wpl : blk[PL_LG-1:0];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) on_way <= '0;
        else begin
            if (sent && wb_op inside {WB_DONE, WB_FAIL})                 on_way[wpl]  <= 1'b0;
            else if (back && op_n == WB_OPEN && wa_status == 4'd0)       on_way[pl_n] <= 1'b1;
            else if (back && op_n == WB_ERFAIL && wa_status != 4'd0)     on_way[pl_n] <= 1'b0;
        end
    always_ff @(posedge clk) begin
        if (sent) pg <= wb_page;
        if (back && op_n == WB_OPEN) way_pg[pl_n] <= sent ? {wb_block[PL_LG +: LB_W], wb_page} : {blk[PL_LG +: LB_W], pg};
    end

    always @(posedge clk) if (seen && rst_n) begin
        a_gone:  assert (!(acts && own_op) || !owed);       // the step that acts on the answer comes after ivo_done
        a_free:  assert (!(owed && (rel_valid || go_valid)));
        a_job:   assert (!ib_ready || (ib_valid && ib_out));
        c_ret:   cover (owed && op == WB_OPEN && ivo_valid && ivo_done);
        c_p0:    cover (owed && op == WB_DONE && p0 && ivo_valid && ivo_done);
        c_job:   cover (ib_ready);
        // what hbf_blk_eng relies on (r_wb there)
        a_open:  assert (!(sent && wb_op == WB_OPEN) || !on_way[wpl]);
        a_rep:   assert (!(sent && wb_op inside {WB_DONE, WB_FAIL, WB_ERFAIL})
                         || (on_way[wpl] && way_pg[wpl] == {wb_block[PL_LG +: LB_W], wb_page} && (wb_op != WB_ERFAIL || wb_page == '0)));
        c_erf:   cover (sent && wb_op == WB_ERFAIL);
    end
endmodule
bind hbf_wr_dir wr_dir_props #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG)) u_props (
    .*, .acts(st == S_ACT), .own_op(op inside {O_OPENED, O_DONE, O_FAILED, O_ERF}));

`ifndef OLD_RTL
// Helps the induction (2 places). A page that has been started is in exactly one of three hands: a question to hbf_blk, hbf_wr_pln,
// a report that waits. So it stays in the table with its key until the answer has been worked off.
module wr_dir_help import hbf_pkg::*, hbf_mgt_pkg::*, hbf_wr_pkg::*; #(
    parameter int PL_LG = 1, parameter int BLK_LG = 1, parameter int LB_W = 1, parameter int UN_LG = 1
) (
    input wire                          clk, rst_n,
    input wire [3:0]                    s, o,                   // state and operation
    input wire [2:0]                    qs, q_op,
    input wire [UN_LG-1:0]              q_u, u, fu, fr_i, rep_i,
    input wire [(1<<UN_LG)-1:0]         used, live, dead, started, judged, fr, askp, fset, iset, at_pln,
    input wire [(1<<UN_LG)-1:0][1:0]    rep,
    input wire [(1<<UN_LG)-1:0][LB_W+BLK_LG+PL_LG-1:0] key,
    input wire [LB_W+BLK_LG+PL_LG-1:0]  k, q_key,
    input wire                          fu_v, fr_any, rep_any, u_live, u_started, u_head, ib_valid, ib_out, asked, owed, g_p0,
    input wire [2:0]                    g_op,
    input wire [LB_W+PL_LG-1:0]         g_blk, ib_block,
    input wire [3:0]                    a_status,
    input wire [1:0]                    ask_wp, ask_rp,
    input wire [1:0][UN_LG-1:0]         ask_m,
    input wire                          a_erase, pbusy,
    input wire [(1<<PL_LG)-1:0]         pl_st, on_way,
    input wire [(1<<PL_LG)-1:0][LB_W+BLK_LG-1:0] way_pg,
    input wire [(1<<UN_LG)-1:0]         at_er,
    input wire [BLK_LG-1:0]             g_pg
);
    localparam int NU = 1 << UN_LG;
    localparam logic [3:0] S_PICK = 4'd0, S_KEY = 4'd1, S_KP = 4'd2, S_CAM = 4'd3, S_DEC = 4'd4, S_RD = 4'd5, S_OV = 4'd6, S_IV = 4'd7, S_ACT = 4'd8;
    localparam logic [3:0] O_CMD = 4'd0, O_ASKED = 4'd1, O_OPENED = 4'd2, O_DONE = 4'd3, O_FAILED = 4'd4, O_ERF = 4'd5, O_KILL = 4'd6, O_IB = 4'd7, O_START = 4'd8;
    localparam logic [2:0] Q_IDLE = 3'd0, Q_KEY = 3'd1, Q_SEND = 3'd2, Q_WAIT = 3'd3, Q_ANS = 3'd4;
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);
    function automatic logic [LB_W+PL_LG-1:0] block(input logic [LB_W+BLK_LG+PL_LG-1:0] x);
        return {x[PL_LG+BLK_LG +: LB_W], x[PL_LG-1:0]};
    endfunction
    wire from_ans = o inside {O_ASKED, O_OPENED, O_DONE, O_FAILED, O_ERF};
    wire own      = o inside {O_OPENED, O_DONE, O_FAILED, O_ERF};
    wire q_own    = qs != Q_IDLE && q_op != WB_ASK;
    wire busy     = s != S_PICK;
    wire late     = s inside {S_KP, S_CAM, S_DEC, S_IV, S_ACT} && !(o inside {O_CMD, O_IB});   // k has been loaded from the table
    wire [1:0] an = ask_wp - ask_rp;                                                            // pages that wait for their ASK
    wire [UN_LG-1:0] a0 = ask_m[ask_rp[0]], a1 = ask_m[!ask_rp[0]];
    always @(posedge clk) if (seen && rst_n) begin
        h_st:   assert (s <= S_ACT && o <= O_START && qs <= Q_ANS && q_op <= WB_ERFAIL
                        && (!(s inside {S_KEY, S_KP}) || !(o inside {O_CMD, O_IB})) && (!(s inside {S_RD, S_OV}) || o == O_CMD)
                        && (s != S_IV || o == O_IB || own));
        h_fu:   assert (!fu_v || !used[fu]);
        h_fr:   assert (!(fr_any && fr[fr_i]) || !askp[fr_i]);
        h_rep:  assert (!rep_any || rep[rep_i] != 2'd0);
        h_op:   assert (!(busy && from_ans) || (qs == Q_ANS && u == q_u && 4'(q_op) + 4'd1 == o));
        h_go:   assert (!(busy && o == O_START) || qs == Q_IDLE);
        h_k:    assert (!late || (k == key[u] && u_live == live[u] && u_started == started[u]));
        h_head: assert (!(late && o == O_START && u_head) || judged[u]);
        h_q:    assert (!(qs inside {Q_SEND, Q_WAIT, Q_ANS}) || q_key == key[q_u]);
        h_qu:   assert (qs == Q_IDLE || (q_own ? live[q_u] && started[q_u] : askp[q_u]));
        h_sets: assert (!(s inside {S_RD, S_OV, S_IV, S_ACT}) || ((fset | iset) & ~(live & ~started)) == '0);
        h_ask:  assert (an <= 2'd2 && (an == 2'd0 || (askp[a0] && !(qs != Q_IDLE && !q_own && q_u == a0)))
                        && (an != 2'd2 || (askp[a1] && a1 != a0 && !(qs != Q_IDLE && !q_own && q_u == a1))));
        h_wait: assert (asked == (qs == Q_WAIT));
        h_blk:  assert (!(qs inside {Q_WAIT, Q_ANS}) || (g_blk == block(q_key) && g_op == q_op && g_p0 == (q_key[PL_LG +: BLK_LG] == '0)));
        h_owed: assert (!owed || (qs == Q_ANS && q_op != WB_ASK && (a_status inside {4'h1, 4'h8} || (q_op != WB_OPEN && g_p0))));
        h_ib:   assert (!(busy && o == O_IB) || (ib_valid && block(k) == ib_block && (s != S_ACT || ib_out)));
    end
    logic [NU-1:0] under, open;
    for (genvar p = 0; p < (1 << PL_LG); p++) begin : plane
        logic [NU-1:0] here, there;
        always_comb for (int v = 0; v < NU; v++) begin
            here[v]  = under[v] && key[v][PL_LG-1:0] == PL_LG'(p);
            there[v] = open[v] && key[v][PL_LG-1:0] == PL_LG'(p);
        end
        always @(posedge clk) if (seen && rst_n) begin
            h_busy: assert (pl_st[p] == (here != '0));
            h_open: assert (on_way[p] == (there != '0));
        end
    end
    always @(posedge clk) if (seen && rst_n) begin
        h_pb:   assert (!(s == S_ACT && o == O_START) || pbusy == pl_st[k[PL_LG-1:0]]);
        h_pg:   assert (!(qs inside {Q_WAIT, Q_ANS}) || g_pg == q_key[PL_LG +: BLK_LG]);
        h_er:   assert (!(qs == Q_ANS && a_erase) || (q_op inside {WB_OPEN, WB_ERFAIL} && g_p0 && a_status == 4'd0));
    end
    for (genvar v = 0; v < NU; v++) begin : unit
        wire in_q = q_own && q_u == UN_LG'(v), in_r = rep[v] != 2'd0;
        wire [PL_LG-1:0]  pl = key[v][PL_LG-1:0];
        wire [BLK_LG-1:0] pg = key[v][PL_LG +: BLK_LG];
        assign under[v] = live[v] && started[v];
        // its OPEN is granted, and its end is not reported yet
        assign open[v]  = under[v] && !(in_q && (qs == Q_ANS ? !(q_op inside {WB_OPEN, WB_ERFAIL}) || a_status != 4'd0
                                                             : q_op == WB_OPEN || (qs == Q_WAIT && q_op != WB_ERFAIL)));
        for (genvar x = 0; x < v; x++) begin : pair
            always @(posedge clk) if (seen && rst_n) h_apart: assert (!(under[v] && under[x]) || pl != key[x][PL_LG-1:0]);
        end
        always @(posedge clk) if (seen && rst_n) begin
            h_plane: assert (!under[v] || pl_st[pl]);
            h_way:   assert (!open[v] || (on_way[pl] && way_pg[pl] == key[v][PL_LG +: LB_W+BLK_LG]));
            h_first: assert (!(under[v] && ((at_pln[v] && at_er[v]) || rep[v] == 2'd3 || (in_q && q_op == WB_ERFAIL))) || pg == '0);
            h_life:  assert ((!live[v] || (used[v] && !dead[v] && !fr[v])) && (!dead[v] || (used[v] && !fr[v])) && (!fr[v] || used[v]));
            h_askp:  assert (!askp[v] || (used[v] && !judged[v] && !(live[v] && started[v])));
            h_hand:  assert (2'(in_q) + 2'(in_r) + 2'(at_pln[v]) == 2'(live[v] && started[v]));
        end
    end
endmodule
bind hbf_wr_dir wr_dir_help #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG)) u_help (
    .*, .s(4'(st)), .o(4'(op)), .qs(3'(qst)), .at_pln(u_props.at_pln), .ib_out(u_props.ib_out), .asked(u_props.asked), .owed(u_props.owed),
    .g_p0(u_props.p0), .g_op(u_props.op), .g_blk(u_props.blk), .ask_wp(u_ask.wp), .ask_rp(u_ask.rp), .ask_m({u_ask.mem[1], u_ask.mem[0]}),
    .on_way(u_props.on_way), .way_pg(u_props.way_pg), .at_er(u_props.at_er), .g_pg(u_props.pg));
`endif
`default_nettype wire
