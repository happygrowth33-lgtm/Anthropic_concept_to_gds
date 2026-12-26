// mesh_router: one plane of the network in one tile. Five inputs, five outputs; every word is a packet of its own. Rule of the ways: soc.md, section 5.4.
//
//   cycle 1   a word arrives in an input queue (i_new, i_h): its way is found and waits beside the queue
//   cycle 2   first word of the queue: every output that has to get a copy picks one input, round robin; the word goes through the switch into o_d
//
// The copies of a word leave one after another, each when its output is free, and the queue moves on after the last one. So a full output never
// holds up the copies for the others, and a word never needs two outputs at the same time: no circle of waiting copies.
// The queues lie in the ports (ss_port, gray_port, own_port). Word and way arrive in the same order, so there is no valid beside i_d.
// While an output is not ready its choice may still change: o_d counts only in the cycle with o_valid and o_ready.
//
// x and y are static. They are decoded once and kept in registers: the first word comes long after the reset.
`default_nettype none
module mesh_router import soc_rec_pkg::*, mesh_pkg::*; #(
    parameter int PLANE  = PLANE_MEM,
    parameter int W      = 2048 + 68,           // header + extra + data
    parameter int DEPTH  = 12,                  // longest input queue
    parameter int Y_MID  = Y_MID_DEF,           // row with the bridge and the vector tiles
    parameter int TURN_N = TURN_N_DEF,          // row in which writes to rows above Y_MID change the column, and words for the other die go to the bridge
    parameter int TURN_S = TURN_S_DEF,          // the same for Y_MID and below
    parameter int SLICE  = 128,
    localparam int HW    = hdr_w(PLANE)
) (
    input  wire                              clk,
    input  wire                              rst_n,
    input  wire  [3:0]                       x,
    input  wire  [4:0]                       y,
    // inputs, order own, north, south, west, east
    input  wire  [N_PORT-1:0]                i_new,         // a word arrives: from the next cycle on it can be read on i_d, in this order
    input  wire  [N_PORT-1:0][HW-1:0]        i_h,           // its header
    output logic [N_PORT-1:0]                i_pop,
    input  wire  [N_PORT-1:0][W-1:0]         i_d,           // first word of the queue
    // outputs
    output logic [N_PORT-1:0]                o_valid,
    input  wire  [N_PORT-1:0]                o_ready,
    output wire  [N_PORT-1:0][W-1:0]         o_d,
    // counters: words sent; cycles in which a word wanted an output that was not ready
    output logic [N_PORT-1:0][31:0]          cnt_sent,
    output logic [N_PORT-1:0][31:0]          cnt_blocked
);
    localparam int D = W - HW;
    // Which input can ever ask for which output [output][input]. Nobody goes back where he came from, except to the own port and to the node at x = 0,
    // which hangs on the west port of column 1 and counts as an own port there (second plane only).
    localparam logic [N_PORT-1:0][N_PORT-1:0] PAIR = {
        5'b01111,                               // to the east: bit = input
        PLANE == PLANE_SEC ? 5'b11111 : 5'b10111,           // west
        5'b11011, 5'b11101, 5'b11111};          // south, north, own

    // ---- where we are
    logic [XM_W-1:0] x_me, x_left, x_right, x_near;         // columns: this one, west, east, this one with x = 0 if that hangs on it
    logic [YM_W-1:0] y_me, y_up, y_down;
    logic            col1, mid;                             // column 1, row of the bridge
    logic            tn_here, tn_up, ts_here, ts_up;        // the two turning rows: this one, further up
    logic            br_here, br_up;                        // row in which words for the other die go east
    always_ff @(posedge clk) begin
        for (int i = 0; i < XM_W; i++) begin
            x_me[i]    <= i == int'(x);
            x_left[i]  <= i <  int'(x);
            x_right[i] <= i >  int'(x);
            x_near[i]  <= i == int'(x) || (i == 0 && x == 4'd1);
        end
        for (int i = 0; i < YM_W; i++) begin
            y_me[i]   <= i == int'(y);
            y_up[i]   <= i <  int'(y);
            y_down[i] <= i >  int'(y);
        end
        col1    <= x == 4'd1;
        mid     <= int'(y) == Y_MID;
        tn_here <= int'(y) == TURN_N;
        tn_up   <= int'(y) >  TURN_N;
        ts_here <= int'(y) == TURN_S;
        ts_up   <= int'(y) >  TURN_S;
        br_here <= int'(y) == Y_MID || (PLANE == PLANE_MEM && int'(y) == (int'(y) < Y_MID ? TURN_N : TURN_S));
        br_up   <= int'(y) > (PLANE == PLANE_SEC || int'(y) == Y_MID ? Y_MID : int'(y) < Y_MID ? TURN_N : TURN_S);
    end

    // ---- way of a word that arrives at port p
    function automatic way_t find(input int p, input logic [HW-1:0] h);
        logic [XM_W-1:0] xm;
        logic [YM_W-1:0] ym;
        logic            left, right, up, down, col, row, far, hwr, others, near, tn, at_turn, turn_up;
        way_t            w;
        xm      = h[HDR_XM_LSB +: XM_W];
        ym      = h[HDR_YM_LSB +: YM_W];
        far     = h[HDR_FAR_LSB];
        hwr     = PLANE == PLANE_MEM && h[HDR_KIND_LSB +: HDR_KIND_W] == HDR_KIND_W'(KIND_HWR);
        left    = |(xm & x_left);
        right   = |(xm & x_right);
        col     = |(xm & x_me);
        up      = |(ym & y_up);
        down    = |(ym & y_down);
        row     = |(ym & y_me);
        near    = |(xm & x_near);
        others  = mid & !(row & !up & !down);               // in the row of the bridge, for other rows too: it came over the bridge
        tn      = |(ym & YM_W'((1 << Y_MID) - 1));          // write to a port above the row of the bridge
        at_turn = tn ? tn_here : ts_here;
        turn_up = tn ? tn_up : ts_up;
        w = '0;
        if (far) begin
            w.keep        = 1'b1;
            w.to[P_EAST]  = br_here;
            w.to[P_NORTH] = !br_here & br_up;
            w.to[P_SOUTH] = !br_here & !br_up;
        end else if (hwr) begin                             // one target
            w.keep        = 1'b1;
            w.to[P_OWN]   = col & row;
            w.to[P_NORTH] = col ? up : !at_turn & turn_up;
            w.to[P_SOUTH] = col ? down : !at_turn & !turn_up;
            w.to[P_WEST]  = !col & at_turn & left;
            w.to[P_EAST]  = !col & at_turn & right;
        end else if (p == P_OWN || p == P_NORTH || p == P_SOUTH || (p == P_WEST && col1)) begin
            w.turn        = 1'b1;
            w.to[P_OWN]   = row & col;
            w.to[P_NORTH] = up & (p != P_NORTH);
            w.to[P_SOUTH] = down & (p != P_SOUTH);
            w.to[P_WEST]  = row & left;
            w.to[P_EAST]  = row & right;
        end else begin                                      // along a row
            w.mid         = others;
            w.to[P_OWN]   = row & col;
            w.to[P_NORTH] = others & near & up;
            w.to[P_SOUTH] = others & near & down;
            w.to[P_WEST]  = p == P_EAST && left && (row || !(others && col1));
            w.to[P_EAST]  = p == P_WEST && right;
        end
        return w;
    endfunction

    // ---- ways of the words in the queues; place 0 belongs to the first word and forgets the copies that have left. Empty places want nothing.
    logic [N_PORT-1:0][DEPTH-1:0]             occ;          // a row of ones
    way_t [N_PORT-1:0][DEPTH-1:0]             q;
    way_t [N_PORT-1:0]                        w_new;
    logic [N_PORT-1:0][N_PORT-1:0]            req, pick, go;                // [output][input]
    logic [N_PORT-1:0][N_PORT-1:0]            left_over;                    // [input][output]
    for (genvar i = 0; i < N_PORT; i++) begin : g_in
        logic [DEPTH-1:0] occ_s, occ_n;
        assign w_new[i] = find(i, i_h[i]);
        for (genvar o = 0; o < N_PORT; o++) begin : g_o
            assign req[o][i]       = PAIR[o][i] & q[i][0].to[o];
            assign left_over[i][o] = q[i][0].to[o] & !go[o][i];
        end
        assign i_pop[i] = occ[i][0] & (left_over[i] == '0);
        assign occ_s    = i_pop[i] ? occ[i] >> 1 : occ[i];
        assign occ_n    = i_new[i] ? (occ_s << 1) | DEPTH'(1) : occ_s;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                occ[i] <= '0;
                q[i]   <= '0;
            end else begin
                occ[i] <= occ_n;
                for (int k = 0; k < DEPTH; k++)
                    if (occ_n[k] & !occ_s[k]) q[i][k] <= w_new[i];
                    else if (i_pop[i])        q[i][k] <= k == DEPTH - 1 ? '0 : q[i][(k + 1) % DEPTH];
                    else if (k == 0)          q[i][0].to <= left_over[i];
            end
    end

    // ---- choice of every output: the first one that asks behind the one served last
    for (genvar o = 0; o < N_PORT; o++) begin : g_out
        logic [N_PORT-1:0] behind, hi;
        assign hi         = req[o] & behind;
        assign pick[o]    = hi != '0 ? hi & (~hi + 1'b1) : req[o] & (~req[o] + 1'b1);
        assign o_valid[o] = |req[o];
        assign go[o]      = pick[o] & {N_PORT{o_ready[o]}};
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) behind <= '0;
            else if (o_valid[o] & o_ready[o])
                for (int i = 0; i < N_PORT; i++) behind[i] <= (pick[o] & N_PORT'((1 << i) - 1)) != '0;
    end

    // ---- switch: the data in slices, the header with its masks
    for (genvar s = 0; s < D; s += SLICE) begin : g_s
        localparam int B = D - s < SLICE ? D - s : SLICE;
        logic [N_PORT-1:0][B-1:0] a, b;
        for (genvar p = 0; p < N_PORT; p++) begin : g_p
            assign a[p]             = i_d[p][s +: B];
            assign o_d[p][s +: B]   = b[p];
        end
        mesh_switch #(.B(B), .PAIR(PAIR)) u (.pick, .i(a), .o(b));
    end
    logic [N_PORT-1:0][N_PORT-1:0][HW-1:0] h;               // [output][input]: header of the copy
    for (genvar i = 0; i < N_PORT; i++) begin : g_h
        logic [HW-1:0]   hi;
        logic [XM_W-1:0] xm, xn;
        logic [YM_W-1:0] ym;
        logic            keep, turn, md;
        assign hi = i_d[i][D +: HW];
        assign xm = hi[HDR_XM_LSB +: XM_W];
        assign ym = hi[HDR_YM_LSB +: YM_W];
        assign {keep, turn, md} = {q[i][0].keep, q[i][0].turn, q[i][0].mid};
        assign xn = md ? xm & x_near : xm;
        always_comb begin
            for (int o = 0; o < N_PORT; o++) h[o][i] = hi;
            h[P_OWN][i][HDR_XM_LSB +: XM_W]   = xn;
            h[P_OWN][i][HDR_YM_LSB +: YM_W]   = md ? y_me : ym;
            h[P_NORTH][i][HDR_XM_LSB +: XM_W] = xn;
            h[P_NORTH][i][HDR_YM_LSB +: YM_W] = keep ? ym : ym & y_up;
            h[P_SOUTH][i][HDR_XM_LSB +: XM_W] = xn;
            h[P_SOUTH][i][HDR_YM_LSB +: YM_W] = keep ? ym : ym & y_down;
            h[P_WEST][i][HDR_XM_LSB +: XM_W]  = keep ? xm : xm & x_left;
            h[P_WEST][i][HDR_YM_LSB +: YM_W]  = turn | (md & col1) ? y_me : ym;
            h[P_EAST][i][HDR_XM_LSB +: XM_W]  = keep ? xm : xm & x_right;
            h[P_EAST][i][HDR_YM_LSB +: YM_W]  = turn ? y_me : ym;
        end
    end
    for (genvar o = 0; o < N_PORT; o++) begin : g_ho
        logic [HW-1:0] m;
        always_comb begin
            m = '0;
            for (int i = 0; i < N_PORT; i++) if (PAIR[o][i]) m |= {HW{pick[o][i]}} & h[o][i];
        end
        assign o_d[o][D +: HW] = m;
    end

    // ---- counters
    logic [N_PORT-1:0] c_sent, c_blocked;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            c_sent      <= '0;
            c_blocked   <= '0;
            cnt_sent    <= '0;
            cnt_blocked <= '0;
        end else begin
            c_sent    <= o_valid & o_ready;
            c_blocked <= o_valid & ~o_ready;
            for (int o = 0; o < N_PORT; o++) begin
                if (c_sent[o])    cnt_sent[o]    <= cnt_sent[o] + 1'b1;
                if (c_blocked[o]) cnt_blocked[o] <= cnt_blocked[o] + 1'b1;
            end
        end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    for (genvar i = 0; i < N_PORT; i++) begin : g_a
        a_room:  assert property (@(posedge clk) disable iff (!rst_n) i_new[i] |-> !occ[i][DEPTH-1]) else $error("mesh_router: more words than the queue has places");
        a_known: assert property (@(posedge clk) disable iff (!rst_n) i_new[i] |-> !$isunknown(i_h[i])) else $error("mesh_router: header unknown");
        a_way:   assert property (@(posedge clk) disable iff (!rst_n) i_new[i] |-> w_new[i].to != '0) else $error("mesh_router: a word that goes nowhere");
        // a write never goes to the row of the bridge: no memory port stands there, and the ways to it could close a circle of links that wait for each other
        a_row:   assert property (@(posedge clk) disable iff (!rst_n) i_new[i] && PLANE == PLANE_MEM && i_h[i][HDR_KIND_LSB +: HDR_KIND_W] == HDR_KIND_W'(KIND_HWR)
                                  |-> !i_h[i][HDR_YM_LSB + Y_MID] || Y_MID == TURN_N || Y_MID == TURN_S) else $error("mesh_router: a write to the row of the bridge");
        // every copy leaves exactly once: a copy that has left is never asked for again before the word is gone
        for (genvar o = 0; o < N_PORT; o++) begin : g_o
            a_pair: assert property (@(posedge clk) disable iff (!rst_n) i_new[i] && w_new[i].to[o] |-> PAIR[o][i]) else $error("mesh_router: a way that does not exist");
            a_once: assert property (@(posedge clk) disable iff (!rst_n) go[o][i] && !i_pop[i] |=> !q[i][0].to[o]) else $error("mesh_router: second copy");
        end
    end
    for (genvar o = 0; o < N_PORT; o++) begin : g_b
        a_one:  assert property (@(posedge clk) disable iff (!rst_n) $onehot0(pick[o])) else $error("mesh_router: two words for one output");
        a_stay: assert property (@(posedge clk) disable iff (!rst_n) o_valid[o] && !o_ready[o] |=> o_valid[o]) else $error("mesh_router: a word was taken back");
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

// mesh_switch: B bits of the switch, five AND-OR multiplexers.
(* keep_hierarchy *)
module mesh_switch import mesh_pkg::*; #(
    parameter int B = 128,
    parameter logic [N_PORT-1:0][N_PORT-1:0] PAIR = '1
) (
    input  wire  [N_PORT-1:0][N_PORT-1:0]    pick,          // [output][input], one hot or 0
    input  wire  [N_PORT-1:0][B-1:0]         i,
    output logic [N_PORT-1:0][B-1:0]         o
);
    always_comb begin
        o = '0;
        for (int p = 0; p < N_PORT; p++)
            for (int k = 0; k < N_PORT; k++)
                if (PAIR[p][k]) o[p] |= {B{pick[p][k]}} & i[k];
    end
endmodule
`default_nettype wire
