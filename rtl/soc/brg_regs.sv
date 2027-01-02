// brg_regs: registers and events of the bridge, the list of what was lost, and the choice of what goes into the second plane of the mesh.
//
//   packets for this node -> registers -> answers  \
//   lost words and packets -> list of 1,024, and an ACK for the place of every lost write  |-> one register -> socket of the second plane
//   link lost, back, given up -> events to the controller, one at a time                   /
//   packets from the other die (brg_srx) -------------------------------------------------'
//
//   +0x100 kind and version    +0x104 errors, a 1 clears the bit: 0 memory word that is not for the other die, 1 place that does not exist, 2 place that is
//                              in use, 3 ACK for a place nobody waits for (own tiles), 4 numbers of the word flits, 5 word for a port that does not exist,
//                              6 ACK of a port for a place that is free, 7 numbers of the packet flits, 8 packet from the other die for this node,
//                              9 packet for this node that it does not know, 10 list full
//   +0x108 hold: bit 0: no words are taken from the mesh      +0x10C on an error ADD 1 to {counter 0+6, x 8+4, y 12+5}, counter 0: none
//   +0x110 + 4 i   0 words out, 1 words in, 2 packets out, 3 packets in, 4 words lost, 5 packets lost, 6 and 7 losses of the upper and lower link,
//                  8 cycles in which a word waited for a place at its port, 9 and 10 cycles without upper and lower link
//   +0x200 state of the upper module [7:0] and the lower one [15:8]: {link given up 6, link up 5, 0, session 3, state 0+3}
//   +0x204 write: start again {lower 1, upper 0}
//   +0x208 number of entries in the list, a write empties it     +0x20C entry that is shown     +0x210, 214, 218 this entry: {plane 68, header 0+68}
`default_nettype none
module brg_regs import brg_pkg::*, mesh_pkg::*, soc_rec_pkg::*; #(
    parameter int X_BR  = 9,
    parameter int Y_MID = Y_MID_DEF,
    parameter int CTL_X = 0,                    // who gets the events
    parameter int CTL_Y = Y_MID_DEF
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               die,
    // packets for this node
    input  wire               loc_valid,
    output wire               loc_ready,
    input  wire  [SW-1:0]     loc_d,
    // packets from the other die
    input  wire               x_valid,
    output wire               x_ready,
    input  wire  [SW-1:0]     x_d,
    // lost
    input  wire               lw_v,
    output wire               lw_ready,
    input  wire  [HDR_MEM-1:0] lw_h,
    input  wire               lp_v,
    output wire               lp_ready,
    input  wire  [HDR_SEC-1:0] lp_h,
    output logic              lost_valid,
    output logic [HDR_MEM:0]  lost_d,
    // second plane, into the mesh
    output logic              si_valid,
    input  wire               si_ready,
    output logic [SW-1:0]     si_d,
    // state and control
    output logic              stop,
    output logic [1:0]        again,
    input  wire  [1:0]        up,
    input  wire  [1:0]        dead,
    input  wire  [1:0][3:0]   state,
    input  wire  [1:0]        ev_lost,          // [0] upper, [1] lower module; see brg_fdi
    input  wire  [1:0]        ev_back,
    input  wire  [1:0]        ev_new,
    input  wire  [8:0]        err_new,
    output wire               err,
    input  wire               n_wout,
    input  wire               n_win,
    input  wire  [1:0]        n_pout,
    input  wire               n_wait,
    // RAM of the list 1,024 x 69
    output wire               l_we,
    output wire  [9:0]        l_waddr,
    output wire  [HDR_MEM:0]  l_wdata,
    output logic              l_re,
    output wire  [9:0]        l_raddr,
    input  wire  [HDR_MEM:0]  l_rdata
);
    localparam int H = EXTRA_W + 512;
    localparam int N_ERR = 11, N_CNT = 11;
    function automatic logic [HDR_SEC-1:0] head(input logic [3:0] kind, input logic [24:0] a, input logic [3:0] x, input logic [4:0] y);
        head = '0;
        head[HDR_KIND_LSB +: HDR_KIND_W] = kind;
        head[HDR_ADDR_LSB +: HDR_ADDR_W] = a;
        head[HDR_XM_LSB +: XM_W] = XM_W'(1) << x;
        head[HDR_YM_LSB +: YM_W] = YM_W'(1) << y;
    endfunction

    // ------------------------------------------------------------ packets for this node: one after the other
    logic        q_v, q_go, q_reg, q_wr, q_rd, q_ack;
    logic [3:0]  q_kind;
    logic [24:0] q_a;
    logic [13:0] q_x;
    logic [31:0] q_w, val;
    logic [1:0]  q_op;
    logic [17:0] q_o;
    logic        ans_v, ans_go;                 // the answer waits
    logic [31:0] ans_w;
    logic [24:0] ans_a;
    logic [3:0]  ans_x;
    logic [4:0]  ans_y;
    assign loc_ready = !q_v || q_go;
    assign q_op  = q_a[A_REG_OP_LSB +: A_REG_OP_W];
    assign q_o   = q_a[A_REG_OFFSET_LSB +: A_REG_OFFSET_W];         // counts words of 32 bits
    assign q_reg = q_kind == 4'(KIND_REG);
    assign q_wr  = q_v && q_reg && q_op == 2'd1 && q_x[X_REG_STROBE_LSB +: X_REG_STROBE_W] == '1;
    assign q_rd  = q_v && q_reg && q_op == 2'd0 && !q_x[X_REG_FAR_LSB];
    assign q_ack = q_v && q_kind == 4'(KIND_ACK) && q_a[A_ACK_WHAT_LSB +: A_ACK_WHAT_W] == 2'd2;
    assign q_go  = q_v && (!q_rd || (!ans_v && !l_re));     // looks at registers only: so_ready hangs on it. l_re: the entry of the list comes in the next cycle
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {q_v, ans_v} <= '0;
        else begin
            q_v   <= (loc_valid && loc_ready) || (q_v && !q_go);
            ans_v <= (q_rd && q_go) || (ans_v && !ans_go);
        end
    always_ff @(posedge clk) begin
        if (loc_ready) begin
            q_kind <= loc_d[H + HDR_KIND_LSB +: HDR_KIND_W];
            q_a    <= loc_d[H + HDR_ADDR_LSB +: HDR_ADDR_W];
            q_x    <= loc_d[512 +: 14];
            q_w    <= loc_d[31:0];
        end
        if (q_rd && q_go) {ans_w, ans_a, ans_y, ans_x} <= {val, q_a, q_x[X_REG_Y_LSB +: X_REG_Y_W], q_x[X_REG_X_LSB +: X_REG_X_W]};
    end

    // ------------------------------------------------------------ registers
    logic [N_ERR-1:0]        bad, bad_new;
    logic [5:0]              ea_c;
    logic [3:0]              ea_x;
    logic [4:0]              ea_y;
    logic [N_CNT-1:0][31:0]  cn;
    logic [10:0]             ln;                // entries in the list
    logic [9:0]              li;
    logic                    ea_v, ea_go, ev_open;
    logic                    lw_go, lp_go, lw_wr;
    assign bad_new = {(lw_go || lp_go) && ln[10], q_v && q_go && !(q_wr || q_rd || q_ack), err_new};
    assign err     = bad != '0;
    always_comb begin
        val = '0;
        case (q_o)
            18'(REG_ID >> 2):       val = 32'h4252_0001;
            18'(REG_ERRORS >> 2):   val = 32'(bad);
            18'(REG_HOLD >> 2):     val = 32'(stop);
            18'('h10C >> 2):        val = {15'd0, ea_y, ea_x, 2'd0, ea_c};
            18'('h200 >> 2):        val = {16'd0, 1'b0, dead[1], up[1], 1'b0, state[1], 1'b0, dead[0], up[0], 1'b0, state[0]};
            18'('h208 >> 2):        val = 32'(ln);
            18'('h20C >> 2):        val = 32'(li);
            18'('h210 >> 2):        val = l_rdata[31:0];
            18'('h214 >> 2):        val = l_rdata[63:32];
            18'('h218 >> 2):        val = 32'(l_rdata[HDR_MEM:64]);
            default: for (int i = 0; i < N_CNT; i++) if (q_o == 18'((REG_PERF >> 2) + i)) val = cn[i];
        endcase
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {bad, ea_c, ea_x, ea_y, ea_v, li, l_re, stop, again, cn} <= '0;
        end else begin
            {again, l_re} <= '0;
            bad  <= (bad & ~(q_wr && q_o == 18'(REG_ERRORS >> 2) ? q_w[N_ERR-1:0] : '0)) | bad_new;
            ea_v <= ((bad_new & ~bad) != '0 && ea_c != '0) || (ea_v && !ea_go);
            if (q_wr)
                case (q_o)
                    18'(REG_HOLD >> 2): stop <= q_w[0];
                    18'('h10C >> 2):    {ea_y, ea_x, ea_c} <= {q_w[16:8], q_w[5:0]};
                    18'('h204 >> 2):    again <= q_w[1:0];
                    18'('h20C >> 2):    {l_re, li} <= {1'b1, q_w[9:0]};
                    default: ;
                endcase
            cn[0]  <= cn[0]  + 32'(n_wout);
            cn[1]  <= cn[1]  + 32'(n_win);
            cn[2]  <= cn[2]  + 32'(n_pout);
            cn[3]  <= cn[3]  + 32'(x_valid && x_ready);
            cn[4]  <= cn[4]  + 32'(lw_go);
            cn[5]  <= cn[5]  + 32'(lp_go);
            cn[6]  <= cn[6]  + 32'(ev_lost[0]);
            cn[7]  <= cn[7]  + 32'(ev_lost[1]);
            cn[8]  <= cn[8]  + 32'(n_wait);
            cn[9]  <= cn[9]  + 32'(!up[0]);
            cn[10] <= cn[10] + 32'(!up[1]);
        end
    assign l_raddr = li;

    // ------------------------------------------------------------ lost: into the list, and the place of a write goes back to its tile
    logic               na_v, na_go;            // this ACK waits
    logic [HDR_SEC-1:0] na_h;
    assign lw_wr    = lw_h[HDR_KIND_LSB +: HDR_KIND_W] == 4'(KIND_HWR);
    assign lw_ready = !lw_wr || !na_v;
    assign lw_go    = lw_v && lw_ready;
    assign lp_ready = !lw_go;
    assign lp_go    = lp_v && lp_ready;
    assign l_we     = (lw_go || lp_go) && !ln[10];
    assign l_waddr  = ln[9:0];
    assign l_wdata  = lw_go ? {1'b0, lw_h} : {1'b1, (HDR_MEM - HDR_SEC)'(0), lp_h};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {na_v, ln, lost_valid} <= '0;
        else begin
            na_v       <= (lw_go && lw_wr) || (na_v && !na_go);
            lost_valid <= lw_go || lp_go;
            ln         <= (q_wr && q_o == 18'('h208 >> 2) ? '0 : ln) + 11'(l_we);
        end
    logic [9:0]  pl;
    logic [3:0]  ax;
    logic [4:0]  ay;
    assign pl = lw_h[HDR_PLACE_LSB +: HDR_PLACE_W];
    always_comb begin
        ax = '0; ay = '0;
        for (int x = 0; x < XM_W; x++) if (lw_h[HDR_XM_LSB + x]) ax |= 4'(x);
        for (int y = 0; y < YM_W; y++) if (lw_h[HDR_YM_LSB + y]) ay |= 5'(y);
    end
    always_ff @(posedge clk) begin
        if (lw_go || lp_go) lost_d <= l_wdata;
        if (lw_ready) na_h <= pl[9] ? head(4'(KIND_ACK), {6'd0, ax, ay, 2'd1, 2'd0, pl[5:0]}, 4'(pl[8:6]) + 4'd1, 5'(Y_MID))
                                    : head(4'(KIND_ACK), {6'd0, ax, ay, 2'd1, 6'd0, pl[1:0]}, 4'(pl[4:2]) + 4'd1, 5'(pl[6:5]) + (pl[7] ? 5'(Y_MID + 2) : 5'd1));
    end

    // ------------------------------------------------------------ events: 1 link lost, 2 back and nothing lost, 3 back, the other die was reset, 4 given up
    logic [1:0][4:1] ev;
    logic [1:0]      dead_q, told;              // "lost" was said, so "back" is of interest
    logic            ev_v, ev_go, ev_m;
    logic [2:0]      ev_c;
    always_comb begin
        ev_m = ev[0] == '0;
        ev_c = '0;
        for (int c = 4; c >= 1; c--) if (ev[ev_m][c]) ev_c = 3'(c);
        ev_v = ev != '0 && !ev_open;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {ev, dead_q, told, ev_open} <= '0;
        else begin
            dead_q <= dead;
            for (int m = 0; m < 2; m++) begin
                if (ev_go && ev_m == 1'(m)) ev[m][ev_c] <= 1'b0;
                if (ev_lost[m]) {ev[m][1], told[m]} <= '1;
                if (ev_back[m] && told[m]) ev[m][2] <= 1'b1;
                if (ev_new[m]  && told[m]) ev[m][3] <= 1'b1;
                if (dead[m] && !dead_q[m]) {ev[m][4], told[m]} <= '1;
                if (ev_back[m] || ev_new[m]) told[m] <= 1'b0;
            end
            ev_open <= ev_go || (ev_open && !(q_ack && q_go));
        end

    // ------------------------------------------------------------ own packets, then the choice between them and those from the other die
    logic               o_v, o_go, o_free, mine, turn;
    logic [HDR_SEC-1:0] o_h, o_n;
    logic [95:0]        o_w;
    assign o_free = !o_v || o_go;
    assign ans_go = o_free && ans_v;
    assign na_go  = o_free && !ans_v && na_v;
    assign ev_go  = o_free && !ans_v && !na_v && ev_v;
    assign ea_go  = o_free && !ans_v && !na_v && !ev_v && ea_v;
    always_comb begin
        o_n = head(4'(KIND_ADD), {11'd0, ea_c, 8'd1}, ea_x, ea_y);
        if (ev_v)  o_n = head(4'(KIND_REC), '0, 4'(CTL_X), 5'(CTL_Y));
        if (na_v)  o_n = na_h;
        if (ans_v) o_n = head(4'(KIND_REG), {ans_a[24:20], 2'd2, ans_a[17:0]}, ans_x, ans_y);
    end
    assign mine    = o_v && (!turn || !x_valid);        // own packets and those from the other die take turns
    assign o_go    = mine && (!si_valid || si_ready);
    assign x_ready = !mine && (!si_valid || si_ready);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {o_v, si_valid, turn} <= '0;
        else begin
            o_v      <= ans_go || na_go || ev_go || ea_go || (o_v && !o_go);
            si_valid <= mine || x_valid || (si_valid && !si_ready);
            if (!si_valid || si_ready) turn <= mine;
        end
    always_ff @(posedge clk) begin
        if (o_free) begin
            o_h <= o_n;
            o_w <= ans_v ? 96'(ans_w) : !na_v && ev_v ? {cn[4] + cn[5], 32'(ln), 4'd0, ev_c, ev_m, 10'd0, die, 5'(Y_MID), 4'(X_BR), 4'd3} : '0;
        end
        if (!si_valid || si_ready) si_d <= mine ? {o_h, (H - 96)'(0), o_w} : x_d;
    end
endmodule
`default_nettype wire
