// hbf_wr_in: the host's side of the write path.
//
//   AW -> one command per cycle, from any port -> inv_page: the page leaves the read buffers, two cycles after AWREADY
//      -> four places -> cm_*: one command at a time to hbf_wr_dir
//   vd_*: what hbf_wr_dir made of it -> list of bursts per port -> W beats -> data memory, one beat per cycle
//
// Every accepted command is invalidated, whatever becomes of it: that has to happen before a read that came later
// asks for the page (it can be there 4 cycles after AWREADY), and nothing is lost by it but one sense. For the same
// reason only one command per cycle is accepted, so no invalidation ever waits for another one. The beats of a refused
// burst are swallowed; its slot goes to hbf_wr_ans (rf_*) after the last one, because no answer may leave before.
//
// aw_ready and w_ready are registers. aw_ready goes round the ports that wait and stays with the last one if nobody
// else does. w_ready is given to a port that waits with a beat, or stays where the last beat came from; behind the last
// beat of a burst there is a gap of one cycle for its port.
`default_nettype none
module hbf_wr_in
    import hbf_pkg::*, hbf_wr_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int X_W    = 12                   // number of a slot, or {waiting page, first beat}
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         up,         // the memories have been cleared after the reset
    input  wire                         flush,      // beats that come now do not count
    output logic                        idle,

    input  wire  [3:0]                  aw_valid,
    output logic [3:0]                  aw_ready,
    input  wire  [3:0][ID_W-1:0]        aw_id,
    input  wire  [3:0][ADDR_W-1:0]      aw_addr,
    input  wire  [3:0][7:0]             aw_len,
    input  wire  [3:0][USER_W-1:0]      aw_user,
    input  wire  [3:0]                  w_valid,
    output logic [3:0]                  w_ready,
    input  wire  [3:0][511:0]           w_data,

    // read path
    output logic                        inv_valid,
    output logic [PAGE_W-1:0]           inv_page,
    output logic                        inv_block,
    input  wire  [PAGE_W-1:0]           pw_page,
    output logic                        pw_in,      // a command for this page waits in here

    // hbf_wr_dir
    output logic                        cm_valid,
    output logic [1:0]                  cm_port,
    output cmd_t                        cm,
    input  wire                         cm_take,
    input  wire                         vd_valid,
    input  wire  [1:0]                  vd_port,
    input  wire                         vd_ref,     // refused
    input  wire  [X_W-1:0]              vd_x,       // its slot; else {waiting page, first beat}
    input  wire  [7:0]                  vd_len,
    input  wire                         ivo_valid,  // take the whole block of ivo_page out of the read buffers
    input  wire  [PAGE_W-1:0]           ivo_page,
    output logic                        ivo_done,   // one cycle: it is on its way
    output logic                        bt_valid,   // this beat is being written
    output logic [X_W-1:0]              bt_x,       // {waiting page, beat}
    output logic                        bt_junk,    // it does not count

    // data memory: even and odd beats apart
    output logic [1:0]                  dm_we,
    output logic [X_W-2:0]              dm_waddr,
    output logic [511:0]                dm_wdata,

    // hbf_wr_ans, per port
    output logic [3:0]                  rf_valid,
    output logic [3:0][X_W-1:0]         rf_slot,
    input  wire  [3:0]                  rf_ready
);
    localparam int CQ_LG = 2;                   // commands that wait for hbf_wr_dir
    localparam int LS_LG = 3;                   // bursts whose data are still to come, per port
    localparam int IN_W  = PL_LG + BLK_LG + LB_W;                   // bits of a page inside the capacity
    typedef struct packed {
        logic               refused;
        logic [X_W-1:0]     x;
        logic [7:0]         len;
    } burst_t;

    // ------------------------------------------------------------ commands
    logic [3:0]                     ag, a_ok, a_rq;     // granted, room in the list of the port, waits without a grant
    logic [3:0][LS_LG:0]            out;                // commands accepted whose data are not all in
    logic                           took, a_any, c_v;
    logic [1:0]                     a_i, t_p, c_p;
    cmd_t                           t, c;               // now, in the last cycle
    cmd_t [(1<<CQ_LG)-1:0]          q;
    logic [(1<<CQ_LG)-1:0][1:0]     q_p;
    logic [(1<<CQ_LG)-1:0]          q_v;
    logic [CQ_LG-1:0]               wp, rp;
    logic [CQ_LG:0]                 cnt;
    logic                           room;
    logic [3:0]                     wl_end;             // last beat of a burst of this port
    logic [6:0]                     over;               // last beat of the burst
    logic [35-IN_W-12:0]            far;                // bits of the address above the capacity

    assign aw_ready = ag;
    always_comb begin
        t_p = '0;
        for (int p = 0; p < 4; p++) if (ag[p]) t_p |= 2'(p);
    end
    assign took = |(aw_valid & ag);
    assign over = {1'b0, aw_addr[t_p][11:6]} + {1'b0, aw_len[t_p][5:0]};
    assign far  = aw_addr[t_p][35:IN_W+12];
    always_comb begin
        t.id   = aw_id[t_p];
        t.page = aw_addr[t_p][12 +: PAGE_W];
        t.beat = aw_addr[t_p][6 +: BEAT_W];
        t.len  = aw_len[t_p];
        t.code = C_OK;
        if (far != '0) t.code = C_ADDR;
        if (aw_user[t_p][8:3] != '0 || aw_user[t_p][1:0] != '0 || aw_addr[t_p][5:0] != '0 || aw_len[t_p][7:6] != '0 || over[6])
            t.code = C_FIELD | code_t'({aw_user[t_p][1:0], 4'd0});
    end

    // one place for the command of this cycle and one for the next
    assign room = cnt + (CQ_LG+1)'(c_v) + (CQ_LG+1)'(took) < (CQ_LG+1)'(1 << CQ_LG);
    always_comb
        for (int p = 0; p < 4; p++) begin
            a_ok[p] = out[p] + (LS_LG+1)'(took && t_p == 2'(p)) < (LS_LG+1)'(1 << LS_LG);
            a_rq[p] = aw_valid[p] && !ag[p] && a_ok[p];
        end
    hbf_rr #(.N(4)) u_aw (.clk, .rst_n, .req(a_rq), .any(a_any), .idx(a_i), .done(a_any && room && up), .done_idx(a_i));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ag  <= '0;
            c_v <= 1'b0;
            q_v <= '0;
            wp  <= '0;
            rp  <= '0;
            cnt <= '0;
            out <= '0;
        end else begin
            ag  <= !up || !room ? '0 : a_any ? 4'd1 << a_i : ag & a_ok;
            c_v <= took;
            if (c_v) begin
                q_v[wp] <= 1'b1;
                wp      <= wp + 1'b1;
            end
            if (cm_take) begin
                q_v[rp] <= 1'b0;
                rp      <= rp + 1'b1;
            end
            if (c_v != cm_take) cnt <= c_v ? cnt + 1'b1 : cnt - 1'b1;
            for (int p = 0; p < 4; p++) begin
                if ((took && t_p == 2'(p)) != wl_end[p])
                    out[p] <= wl_end[p] ? out[p] - 1'b1 : out[p] + 1'b1;
            end
        end
    always_ff @(posedge clk) begin
        if (took) begin
            c   <= t;
            c_p <= t_p;
        end
        if (c_v) begin
            q[wp]   <= c;
            q_p[wp] <= c_p;
        end
    end
    assign cm_valid = q_v[rp];
    assign cm_port  = q_p[rp];
    assign cm       = q[rp];

    // from the cycle after AWREADY until hbf_wr_dir has the command in its table
    always_comb begin
        pw_in = c_v && c.code == C_OK && c.page == pw_page;
        for (int i = 0; i < 1 << CQ_LG; i++) pw_in |= q_v[i] && q[i].code == C_OK && q[i].page == pw_page;
    end

    // ------------------------------------------------------------ out of the read buffers: pages first, they are urgent
    assign ivo_done = ivo_valid && !c_v;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) inv_valid <= 1'b0;
        else        inv_valid <= c_v || ivo_valid;
    always_ff @(posedge clk) begin
        inv_block <= !c_v;
        inv_page  <= c_v ? c.page : ivo_page;
    end

    // ------------------------------------------------------------ data
    burst_t [3:0]       l;                      // oldest burst of the port
    logic   [3:0]       l_v, l_last, tk, can, sure, g, rf_v;
    logic   [3:0][7:0]  k;                      // its beats so far
    logic   [3:0][X_W-1:0] rf_x;
    logic   [1:0]       s_i, d_i, g_i;
    logic               s_any, d_any, bt_ref;
    logic [BEAT_W-1:0]  bt_nx;
    for (genvar p = 0; p < 4; p++) begin : data
        logic unused_rdy;                       // `out` keeps the list from running over
        hbf_fifo #(.W($bits(burst_t)), .LG(LS_LG)) u_l (
            .clk, .rst_n, .i_valid(vd_valid && vd_port == 2'(p)), .i_ready(unused_rdy), .i_data({vd_ref, vd_x, vd_len}),
            .o_valid(l_v[p]), .o_ready(wl_end[p]), .o_data(l[p]));
        assign l_last[p] = k[p] == l[p].len;
        assign tk[p]     = g[p] && w_valid[p];
        assign wl_end[p] = tk[p] && l_last[p];
        assign can[p]    = l_v[p] && !wl_end[p] && !(l[p].refused && rf_v[p]);
        assign sure[p]   = can[p] && w_valid[p] && !g[p];
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                k[p]    <= '0;
                rf_v[p] <= 1'b0;
            end else begin
                if (tk[p]) k[p] <= l_last[p] ? '0 : k[p] + 1'b1;
                if (wl_end[p] && l[p].refused) rf_v[p] <= 1'b1;
                else if (rf_ready[p])          rf_v[p] <= 1'b0;
            end
        always_ff @(posedge clk) if (wl_end[p] && l[p].refused) rf_x[p] <= l[p].x;
    end
    assign w_ready  = g;
    assign rf_valid = rf_v;
    assign rf_slot  = rf_x;
    hbf_rr #(.N(4)) u_s (.clk, .rst_n, .req(sure), .any(s_any), .idx(s_i), .done(s_any), .done_idx(s_i));
    hbf_rr #(.N(4)) u_d (.clk, .rst_n, .req(can), .any(d_any), .idx(d_i), .done(1'b0), .done_idx(2'd0));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)              g <= '0;
        else if (s_any)          g <= 4'd1 << s_i;
        else if ((g & can) == 0) g <= d_any ? 4'd1 << d_i : '0;

    always_comb begin
        g_i = '0;
        for (int p = 0; p < 4; p++) if (g[p]) g_i |= 2'(p);
    end
    assign bt_ref = l[g_i].refused;
    assign bt_nx  = l[g_i].x[BEAT_W-1:0] + k[g_i][BEAT_W-1:0];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            bt_valid <= 1'b0;
            dm_we    <= '0;
        end else begin
            bt_valid <= |tk && !bt_ref;
            dm_we    <= {2{|tk && !bt_ref}} & {bt_nx[0], !bt_nx[0]};
        end
    always_ff @(posedge clk) begin
        bt_x     <= {l[g_i].x[X_W-1:BEAT_W], bt_nx};
        bt_junk  <= flush;
        if (|tk) dm_wdata <= w_data[g_i];
    end
    assign dm_waddr = bt_x[X_W-1:1];

    assign idle = !c_v && q_v == '0 && l_v == '0 && rf_v == '0 && !bt_valid && !inv_valid;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_queue: assert property (@(posedge clk) disable iff (!rst_n) c_v |-> !q_v[wp]) else $error("command queue ran over");
    a_take:  assert property (@(posedge clk) disable iff (!rst_n) cm_take |-> cm_valid);
    a_out:   assert property (@(posedge clk) disable iff (!rst_n) wl_end != '0 |-> out != '0);
    a_iv:    assert property (@(posedge clk) disable iff (!rst_n) took |=> ##1 inv_valid && !inv_block);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
