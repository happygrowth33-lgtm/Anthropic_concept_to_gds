// What mesh_router has to do for one word, any word, at any time: checker for prove.py, bound into the module.
//
// One word is marked when it arrives: any input, any header, any moment. While it is the first of its queue, every output that the rule names has to get one copy with the
// masks that the rule names, no other output may get one, and the queue moves on with the last copy. What holds for the marked word holds for all.
// The rule is written once more from the text of soc.md 5.4, not from the RTL. The data below the header are three bits here: the number of the input.
`default_nettype none
module prove_router import soc_rec_pkg::*, mesh_pkg::*; #(
    parameter int PLANE = 0, parameter int HW = 68, parameter int W = 71, parameter int DEPTH = 12, parameter int Y_MID = 6, parameter int TURN_N = 5, parameter int TURN_S = 7
) (
    input wire                      clk, rst_n,
    input wire [3:0]                x,
    input wire [4:0]                y,
    input wire [4:0]                i_new, i_pop, o_valid, o_ready,
    input wire [4:0][HW-1:0]        i_h,
    input wire [4:0][W-1:0]         i_d, o_d,
    // inside the router: places in use, ways of the words, where we are
    input wire [4:0][DEPTH-1:0]     occ,
    input wire [4:0][DEPTH-1:0][7:0] q,
    input wire [9:0]                x_me, x_left, x_right, x_near,
    input wire [16:0]               y_me, y_up, y_down,
    input wire                      col1, mid, tn_here, tn_up, ts_here, ts_up, br_here, br_up
);
    localparam int OWN = 0, NORTH = 1, SOUTH = 2, WEST = 3, EAST = 4;
    localparam int FAR = 27, KIND = 54;
    logic run;                                                          // the first cycle is the reset, no other one is
    initial run = 1'b0;
    always_ff @(posedge clk) run <= 1'b1;
    always @(posedge clk) r_reset: assume (rst_n == run);

    // ---- place of the router: any, but it does not move
    logic [3:0] xq;
    logic [4:0] yq;
    always_ff @(posedge clk) {xq, yq} <= {x, y};
    always @(posedge clk) r_place: assume (x >= 4'd1 && x <= 4'd8 && y <= 5'd12 && (!run || {xq, yq} == {x, y}));

    // ---- the rule
    typedef struct packed { logic [4:0] to; logic [4:0][9:0] xm; logic [4:0][16:0] ym; } copies_t;
    function automatic copies_t rule(input logic [2:0] from, input logic [HW-1:0] h);
        copies_t     r;
        logic [9:0]  xm, le, ri, me, near;
        logic [16:0] ym, up, dn, ro;
        logic        far, hwr, high, bridge;
        logic [4:0]  goal;
        xm = h[9:0]; ym = h[26:10]; far = h[FAR]; hwr = PLANE == 0 && h[KIND +: 4] == 4'd2;
        me = 10'(1) << x; ro = 17'(1) << y;
        le = xm & (me - 1'b1); ri = xm & ~(me - 1'b1) & ~me;
        up = ym & (ro - 1'b1); dn = ym & ~(ro - 1'b1) & ~ro;
        near = xm & (me | 10'(x == 4'd1));                              // column 1 takes x = 0 with it
        r.to = '0;
        for (int o = 0; o < 5; o++) begin r.xm[o] = xm; r.ym[o] = ym; end
        if (far) begin
            goal = PLANE == 1 || int'(y) == Y_MID ? 5'(Y_MID) : int'(y) < Y_MID ? 5'(TURN_N) : 5'(TURN_S);
            r.to[y == goal ? EAST : y > goal ? NORTH : SOUTH] = 1'b1;
        end else if (hwr) begin
            high = 1'b0;                                                // target above the row of the bridge
            for (int j = 0; j < Y_MID; j++) if (ym[j]) high = 1'b1;
            goal = high ? 5'(TURN_N) : 5'(TURN_S);
            if ((xm & me) != '0) r.to[(ym & ro) != '0 ? OWN : up != '0 ? NORTH : SOUTH] = 1'b1;
            else if (y == goal)  r.to[le != '0 ? WEST : EAST] = 1'b1;
            else                 r.to[y > goal ? NORTH : SOUTH] = 1'b1;
        end else if (from <= 3'd2 || (PLANE == 1 && from == 3'(WEST) && x == 4'd1)) begin
            r.to[NORTH] = up != '0 && from != 3'(NORTH); r.ym[NORTH] = up;
            r.to[SOUTH] = dn != '0 && from != 3'(SOUTH); r.ym[SOUTH] = dn;
            if ((ym & ro) != '0) begin
                r.to[OWN]  = (xm & me) != '0;
                r.to[WEST] = le != '0; r.xm[WEST] = le; r.ym[WEST] = ro;
                r.to[EAST] = ri != '0; r.xm[EAST] = ri; r.ym[EAST] = ro;
            end
        end else begin
            bridge = int'(y) == Y_MID && (ym & ~ro) != '0;              // the word came over the bridge and is for other rows too
            r.to[OWN] = (xm & me) != '0 && (ym & ro) != '0;
            if (from == 3'(WEST)) begin r.to[EAST] = ri != '0; r.xm[EAST] = ri; end
            else                  begin r.to[WEST] = le != '0; r.xm[WEST] = le; end
            if (bridge) begin
                r.to[NORTH] = near != '0 && up != '0; r.xm[NORTH] = near; r.ym[NORTH] = up;
                r.to[SOUTH] = near != '0 && dn != '0; r.xm[SOUTH] = near; r.ym[SOUTH] = dn;
                if (x == 4'd1) begin r.to[WEST] = xm[0] && (ym & ro) != '0 && from == 3'(EAST); r.ym[WEST] = ro; end
            end
        end
        return r;
    endfunction
    // ---- what may arrive at an input: what a neighbour that follows the rule can send there
    function automatic logic legal(input logic [2:0] from, input logic [HW-1:0] h);
        logic [9:0]  xm, me;
        logic [16:0] ym, ro, down, up;                                  // this row and those below; this row and those above
        logic        ok, hwr, unit;
        logic [4:0]  goal;
        xm = h[9:0]; ym = h[26:10]; me = 10'(1) << x; ro = 17'(1) << y;
        down = ~(ro - 1'b1); up = (ro << 1) - 1'b1;
        hwr  = PLANE == 0 && h[KIND +: 4] == 4'd2;
        unit = from == 3'(OWN) || (PLANE == 1 && from == 3'(WEST) && x == 4'd1);                       // fresh from a unit
        ok = xm != '0 && ym != '0 && !xm[9] && ym[16:13] == '0 && (PLANE == 1 || !xm[0]);
        if (hwr) ok &= (xm & (xm - 1'b1)) == '0 && (ym & (ym - 1'b1)) == '0 && !ym[Y_MID];             // a write has one target, never in the row of the bridge
        if (h[FAR]) begin                                               // on its way to the bridge
            goal = PLANE == 1 || int'(y) == Y_MID ? 5'(Y_MID) : int'(y) < Y_MID ? 5'(TURN_N) : 5'(TURN_S);
            ok &= unit || (from == 3'(WEST) && y == goal) || (from == 3'(NORTH) && y <= goal) || (from == 3'(SOUTH) && y >= goal);
        end else if (hwr) begin
            goal = 5'(TURN_S);
            for (int j = 0; j < Y_MID; j++) if (ym[j]) goal = 5'(TURN_N);
            if (from == 3'(WEST))  ok &= y == goal && (xm & ~(me - 1'b1)) != '0;
            if (from == 3'(EAST))  ok &= y == goal && (xm & ((me << 1) - 1'b1)) != '0;
            if (from == 3'(NORTH)) ok &= (xm & me) != '0 ? (ym & down) != '0 : y <= goal;
            if (from == 3'(SOUTH)) ok &= (xm & me) != '0 ? (ym & up) != '0 : y >= goal;
        end else if (!unit) begin
            if (from == 3'(EAST))  ok &= (ym == ro || int'(y) == Y_MID) && (xm & ((me << 1) - 1'b1)) != '0;     // along a row only this row is left, except behind the bridge
            if (from == 3'(WEST))  ok &= ym == ro && (xm & ~(me - 1'b1)) != '0;
            if (from == 3'(NORTH)) ok &= (ym & down) != '0;
            if (from == 3'(SOUTH)) ok &= (ym & up) != '0;
        end
        return ok && !(PLANE == 0 && from == 3'(WEST) && x == 4'd1);
    endfunction

    // ---- queues, counted from outside, and the marked word
    logic [4:0][3:0] n;
    logic [2:0]      ci, ci_any;                                        // the chosen input: any, constant
    logic            mark_any, marked;
    logic [3:0]      pos;                                               // place of the marked word in its queue, 1: first, 0: not there
    logic [HW-1:0]   hm;
    logic [4:0]      sent, fire;
    copies_t         due;
    always_ff @(posedge clk)
        if (!rst_n) begin
            n <= '0; ci <= ci_any; marked <= 1'b0; pos <= '0; sent <= '0; hm <= '0;
        end else begin
            for (int i = 0; i < 5; i++) n[i] <= n[i] + 4'(i_new[i]) - 4'(i_pop[i]);
            if (i_new[ci] && mark_any && !marked) begin
                marked <= 1'b1; hm <= i_h[ci]; pos <= n[ci] + 4'd1 - 4'(i_pop[ci]);
            end else if (pos != '0 && i_pop[ci]) pos <= pos - 1'b1;
            sent <= sent | fire;
        end
    assign due = rule(ci, hm);
    always @(posedge clk) r_ci: assume (ci_any <= 3'd4);
    always @(posedge clk) r_first: assume (!(pos == 4'd1) || (i_d[ci][W-1 -: HW] == hm));
    for (genvar i = 0; i < 5; i++) begin : g_i
        always @(posedge clk) r_room: assume (!(i_new[i]) || (n[i] < 4'(DEPTH)));
        always @(posedge clk) r_tag: assume (i_d[i][2:0] == 3'(i));
        always @(posedge clk) r_legal: assume (!(i_new[i]) || (legal(3'(i), i_h[i])));
        always @(posedge clk) a_pop: assert (!(rst_n && i_pop[i]) || (n[i] != '0));
        always @(posedge clk) h_occ: assert (!(rst_n) || (occ[i] == DEPTH'((1 << n[i]) - 1) && n[i] <= 4'(DEPTH)));
    end
    for (genvar o = 0; o < 5; o++) begin : g_o
        wire [HW-1:0] h = o_d[o][W-1 -: HW];
        assign fire[o] = rst_n && pos == 4'd1 && o_valid[o] && o_ready[o] && o_d[o][2:0] == 3'(ci);
        always @(posedge clk) a_from: assert (!(rst_n && o_valid[o]) || (o_d[o][2:0] <= 3'd4 && n[o_d[o][2:0]] != '0));         // every word that leaves is the first of a queue
        always @(posedge clk) a_due: assert (!(fire[o]) || (due.to[o] && !sent[o]));
        always @(posedge clk) a_rest: assert (!(fire[o]) || (h[HW-1:27] == hm[HW-1:27]));                                        // far, bad, addr, kind, place stay
        if (o == OWN) begin : g_own
            always @(posedge clk) a_own: assert (!(fire[o]) || (h[x] && h[10 + y]));
        end else begin : g_copy
            always @(posedge clk) a_masks: assert (!(fire[o]) || (h[9:0] == due.xm[o] && h[26:10] == due.ym[o]));
        end
        // nobody is passed over for ever: at most four others go first
        logic [2:0] others;
        wire        waits = rst_n && pos == 4'd1 && due.to[o] && !sent[o] && o_valid[o];
        always_ff @(posedge clk) if (!rst_n || !waits || fire[o]) others <= '0; else if (o_ready[o]) others <= others + 1'b1;
        always @(posedge clk) a_ask: assert (!(rst_n && pos == 4'd1 && due.to[o] && !sent[o]) || (o_valid[o]));
        always @(posedge clk) a_turn: assert (!rst_n || others <= 3'd4);
    end
    always @(posedge clk) a_last: assert (!(rst_n && pos == 4'd1) || (i_pop[ci] == ((sent | fire) == due.to)));
    always @(posedge clk) a_goes: assert (!(rst_n && pos != '0) || (due.to != '0));
    // helpers for the induction: what the router keeps about the marked word
    wire keep = hm[FAR] || (PLANE == 0 && hm[KIND +: 4] == 4'd2);
    wire turn = !keep && (ci <= 3'd2 || (ci == 3'(WEST) && x == 4'd1));
    wire over = !keep && !turn && int'(y) == Y_MID && (hm[26:10] & ~(17'(1) << y)) != '0;
    always @(posedge clk) h_ci: assert (!(rst_n) || (ci <= 3'd4));
    always @(posedge clk) h_pos: assert (!(rst_n) || (pos <= n[ci] && (marked || pos == '0) && (marked || sent == '0)));
    always @(posedge clk) h_sent: assert (!(rst_n && pos != '0) || (pos == 4'd1 ? (sent & ~due.to) == '0 && sent != due.to : sent == '0));
    always @(posedge clk) h_legal: assert (!(rst_n && pos != '0) || (legal(ci, hm)));
    for (genvar k = 0; k < DEPTH; k++) begin : g_k
        always @(posedge clk) h_way: assert (!(rst_n && pos == 4'(k + 1)) || (q[ci][k] == {due.to & ~sent, keep, turn, over}));
        for (genvar i = 0; i < 5; i++) begin : g_e
            always @(posedge clk) h_empty: assert (!(rst_n && n[i] <= 4'(k)) || (q[i][k][7:3] == '0));
        end
    end
    wire [9:0]  me = 10'(1) << x;
    wire [16:0] ro = 17'(1) << y;
    wire [4:0]  exit_row = PLANE == 1 || int'(y) == Y_MID ? 5'(Y_MID) : int'(y) < Y_MID ? 5'(TURN_N) : 5'(TURN_S);
    always @(posedge clk) h_x: assert (!rst_n || (x_me == me && x_left == me - 1'b1 && x_right == ~(me | (me - 1'b1)) && x_near == (me | 10'(x == 4'd1)) && col1 == (x == 4'd1)));
    always @(posedge clk) h_y: assert (!rst_n || (y_me == ro && y_up == ro - 1'b1 && y_down == ~(ro | (ro - 1'b1)) && mid == (int'(y) == Y_MID)));
    always @(posedge clk) h_t: assert (!rst_n || (tn_here == (int'(y) == TURN_N) && tn_up == (int'(y) > TURN_N) && ts_here == (int'(y) == TURN_S) && ts_up == (int'(y) > TURN_S)
                                                  && br_here == (y == exit_row) && br_up == (y > exit_row)));
    // it can happen at all
    always @(posedge clk) c_five: cover (rst_n && pos == 4'd1 && i_pop[ci] && sent != '0 && $countones(due.to) >= 4);
    always @(posedge clk) c_full: cover (rst_n && n[0] == 4'(DEPTH) && pos == 4'(DEPTH));
endmodule
bind mesh_router prove_router #(.PLANE(PLANE), .HW(HW), .W(W), .DEPTH(DEPTH), .Y_MID(Y_MID), .TURN_N(TURN_N), .TURN_S(TURN_S)) u_prove (.*);
`default_nettype wire
