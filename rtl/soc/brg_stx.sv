// brg_stx: packets of the second plane on their way to the other die, sending side.
//
//   out of the mesh -> register -> for this node: brg_regs | ACK of a port for one of the places 96 to 127: becomes the ACK for the tile in the other die
//                               -> three banks of 32 packets, number modulo 3 -> up to three in a flit, each at the place of its bank
//
// A packet stays in its bank until the other side has passed it on. So a lost link costs nothing: the sender goes back to the packet that the other side
// names. `drop`: the other side has forgotten the session, everything that it has not taken is reported as lost. `dead`: whatever comes is lost at once.
`default_nettype none
module brg_stx import brg_pkg::*, mesh_pkg::*, soc_rec_pkg::*; #(
    parameter int Y_MID  = Y_MID_DEF,
    parameter int TURN_N = TURN_N_DEF,
    parameter int TURN_S = TURN_S_DEF,
    parameter int FAR_S  = 12
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               so_valid,
    output wire               so_ready,
    input  wire  [SW-1:0]     so_d,
    // packets for this node
    output wire               loc_valid,
    input  wire               loc_ready,
    output wire  [SW-1:0]     loc_d,
    // ACK of a port: brg_wrx knows which place in the other die it belongs to
    output wire               ack_v,
    output wire               ack_go,
    output wire  [4:0]        ack_port,
    output wire  [4:0]        ack_place,
    input  wire               o_live,
    input  wire  [9:0]        o_place,
    // link
    input  wire               up,
    input  wire               dead,
    input  wire               drop,
    input  wire               load,
    input  wire  [7:0]        p_got,
    input  wire  [7:0]        p_taken,
    output wire               busy,
    output wire               d_valid,
    input  wire               d_ready,
    output wire  [BODY-1:0]   d_body,
    output wire  [6:0]        d_mark,
    output wire  [5:0]        d_num,
    output logic              lost_v,
    input  wire               lost_ready,
    output logic [HDR_SEC-1:0] lost_h,
    output wire  [1:0]        n_pkt,            // counts: packets that go into a flit now
    // RAMs: three times 32 x 634
    output wire  [2:0]        b_we,
    output wire  [2:0][4:0]   b_waddr,
    output wire  [SW-1:0]     b_wdata,
    output wire  [2:0]        b_re,
    output wire  [2:0][4:0]   b_raddr,
    input  wire  [2:0][SW-1:0] b_rdata
);
    localparam int H = EXTRA_W + 512;           // lowest bit of the header in a packet
    localparam logic [7:0] DEPTH = 8'd96;
    typedef enum logic [2:0] {W_IDLE, W_LOAD, W_BACK, W_FETCH, W_SHOW} walk_t;
    walk_t ws;
    logic  ending;                              // the session is over, everything is reported
    assign busy = ws != W_IDLE;

    // ------------------------------------------------------------ out of the mesh
    logic          s1_v, s2_v, s2_ack, s1_far, s1_a0, s1_go, s2_go, s2_free, alive;
    logic [SW-1:0] s1, s2;
    logic [24:0]   a1;
    assign a1        = s1[H + HDR_ADDR_LSB +: HDR_ADDR_W];
    assign s1_far    = s1[H + HDR_FAR_LSB];
    assign s1_a0     = !s1_far && s1[H + HDR_KIND_LSB +: HDR_KIND_W] == 4'(KIND_ACK) && a1[A_ACK_WHAT_LSB +: A_ACK_WHAT_W] == 2'd0 && a1[A_ACK_PLACE_LSB+5 +: 3] == 3'd3;
    assign s2_free   = !s2_v || s2_go;
    assign loc_valid = s1_v && !s1_far && !s1_a0;
    assign loc_d     = s1;
    assign s1_go     = s1_v && (loc_valid ? loc_ready : s2_free);
    assign so_ready  = alive && (!s1_v || s1_go);
    assign ack_v     = s1_v && s1_a0;
    assign ack_go    = s2_free;
    assign ack_place = a1[A_ACK_PLACE_LSB +: 5];
    assign ack_port  = {3'(a1[A_ACK_X_LSB +: A_ACK_X_W] - 4'd1),
                        a1[A_ACK_Y_LSB +: A_ACK_Y_W] == 5'(TURN_N) ? 2'd1 : a1[A_ACK_Y_LSB +: A_ACK_Y_W] == 5'(TURN_S) ? 2'd2 : a1[A_ACK_Y_LSB +: A_ACK_Y_W] == 5'(FAR_S) ? 2'd3 : 2'd0};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {alive, s1_v, s2_v, s2_ack} <= '0;
        else begin
            alive <= 1'b1;
            s1_v  <= (so_valid && so_ready) || (s1_v && !s1_go);
            s2_v  <= (s1_go && !loc_valid) || (s2_v && !s2_go);
            if (s2_free) s2_ack <= s1_a0;
        end
    always_ff @(posedge clk) begin
        if (so_ready) s1 <= so_d;
        if (s2_free)  s2 <= s1;
    end

    // the ACK for the tile in the other die: the port stays named, the place is the number that the tile knows
    logic [HDR_SEC-1:0] ah;
    logic [24:0]        aa;
    logic               o_vec;
    assign aa    = s2[H + HDR_ADDR_LSB +: HDR_ADDR_W];
    assign o_vec = o_place[9];
    always_comb begin
        ah = '0;
        ah[HDR_FAR_LSB] = 1'b1;
        ah[HDR_KIND_LSB +: HDR_KIND_W] = 4'(KIND_ACK);
        ah[HDR_XM_LSB +: XM_W] = XM_W'(2) << (o_vec ? o_place[8:6] : o_place[4:2]);
        ah[HDR_YM_LSB +: YM_W] = o_vec ? YM_W'(1) << Y_MID : (o_place[7] ? YM_W'(4) << Y_MID : YM_W'(2)) << o_place[6:5];
        ah[HDR_ADDR_LSB + A_ACK_X_LSB +: A_ACK_X_W] = aa[A_ACK_X_LSB +: A_ACK_X_W];
        ah[HDR_ADDR_LSB + A_ACK_Y_LSB +: A_ACK_Y_W] = aa[A_ACK_Y_LSB +: A_ACK_Y_W];
        ah[HDR_ADDR_LSB + A_ACK_WHAT_LSB +: A_ACK_WHAT_W] = 2'd1;
        ah[HDR_ADDR_LSB + A_ACK_PLACE_LSB +: A_ACK_PLACE_W] = o_vec ? {2'd0, o_place[5:0]} : {6'd0, o_place[1:0]};
    end

    // ------------------------------------------------------------ three banks. The numbers of the packets count from the beginning of the session, the places do not
    logic [7:0]      put_n, sent, rel;          // packets that came in; next one to be sent; first one that is still needed
    logic [1:0]      w_b, s_b;                  // bank and row of the next packet to come and of the next one to be sent
    logic [5:0]      w_r, s_r;
    logic            free, wr, lost_free, fwd;
    logic [2:0]      bv, tk, fetch;
    logic [2:0][5:0] rp, wp;
    logic            fin;                       // all is reported: the next session begins with bank 0, as in the other bridge
    logic            same;                      // p_taken belongs to the session of these packets; it does until the session is over, link or not
    assign free      = 8'(put_n - rel) != DEPTH;
    assign lost_free = !lost_v || lost_ready;
    assign fwd       = !s2_ack || o_live;       // an ACK for a word of a session that is over ends here
    assign s2_go     = s2_v && !busy && !drop && (!fwd || (dead ? lost_free : free));
    assign wr        = s2_go && fwd && !dead;
    assign b_wdata   = s2_ack ? {ah, H'(0)} : s2;
    for (genvar b = 0; b < 3; b++) begin : g_b
        assign wp[b]      = w_r + 6'(2'(b) < w_b);
        assign b_we[b]    = wr && w_b == 2'(b);
        assign b_waddr[b] = w_r[4:0];
        assign fetch[b]   = (!bv[b] || tk[b]) && rp[b] != wp[b] && (ws == W_IDLE || ws == W_FETCH || ws == W_SHOW) && !load && !drop;
        assign b_raddr[b] = rp[b][4:0];
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {bv[b], rp[b]} <= '0;
            else if (fin) {bv[b], rp[b]} <= '0;
            else if (ws == W_LOAD || ws == W_BACK || load || drop) begin
                bv[b] <= 1'b0;
                rp[b] <= s_r + 6'(2'(b) < s_b);
            end else begin
                bv[b] <= fetch[b] || (bv[b] && !tk[b]);
                rp[b] <= rp[b] + 6'(fetch[b]);
            end
    end
    assign b_re = fetch;

    // ------------------------------------------------------------ up to three packets in a flit
    logic [2:0] run, d_mark_b;                  // the first, second, third packet can go; the banks they come from
    logic [7:0] under;                          // packets under way
    logic [1:0] n_go;
    logic       d_go;
    function automatic logic [1:0] bank(input logic [1:0] b, input logic [1:0] add);        // modulo 3
        logic [2:0] s;
        s = 3'(b) + 3'(add);
        return s >= 3'd3 ? 2'(s - 3'd3) : s[1:0];
    endfunction
    assign under = sent - p_taken;
    always_comb begin
        run[0] = bv[bank(s_b, 2'd0)] && under < DEPTH;
        run[1] = run[0] && bv[bank(s_b, 2'd1)] && under < DEPTH - 8'd1;
        run[2] = run[1] && bv[bank(s_b, 2'd2)] && under < DEPTH - 8'd2;
        d_mark_b = '0;
        for (int i = 0; i < 3; i++) if (run[i]) d_mark_b[bank(s_b, 2'(i))] = 1'b1;
    end
    assign d_valid = run[0] && ws == W_IDLE;
    assign d_mark  = {4'd0, d_mark_b};
    assign d_num   = sent[5:0];
    assign d_body  = BODY'({b_rdata[2], b_rdata[1], b_rdata[0]});
    assign d_go    = d_valid && d_ready;
    assign n_go    = d_go ? 2'(run[0]) + 2'(run[1]) + 2'(run[2]) : 2'd0;
    assign n_pkt   = n_go;

    // ------------------------------------------------------------ back to the packet that the other side names, or report everything that it has not taken
    logic       show, show_go, own;             // a packet is reported; it is an ACK that the bridge made itself: nobody misses it
    logic [HDR_SEC-1:0] sh;
    assign sh      = b_rdata[s_b][H +: HDR_SEC];
    assign own     = sh[HDR_KIND_LSB +: HDR_KIND_W] == 4'(KIND_ACK) && sh[HDR_ADDR_LSB + A_ACK_WHAT_LSB +: A_ACK_WHAT_W] == 2'd1;
    assign show    = ws == W_SHOW && bv[s_b];
    assign show_go = show && (own || lost_free);
    assign fin     = ws == W_SHOW && sent == put_n;
    assign tk      = d_go ? d_mark_b : show_go ? 3'b001 << s_b : 3'b000;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {put_n, sent, rel, w_b, s_b, w_r, s_r, ending, lost_v, same} <= '0;
            ws <= W_IDLE;
        end else begin
            if (lost_ready) lost_v <= 1'b0;
            if (wr) begin
                put_n <= put_n + 1'b1;
                w_b   <= bank(w_b, 2'd1);
                w_r   <= w_r + 6'(w_b == 2'd2);
            end
            same <= !drop && (up || same);
            if (same && !drop && 8'(p_taken - rel) < 8'd128) rel <= p_taken;
            if (d_go) begin
                sent <= sent + 8'(n_go);
                s_b  <= bank(s_b, n_go);
                s_r  <= s_r + 6'(3'(s_b) + 3'(n_go) >= 3'd3);
            end
            case (ws)
                W_IDLE: begin
                    if (load) ws <= W_LOAD;
                    if (drop) begin ws <= W_BACK; ending <= 1'b1; end
                    if (dead && !drop && s2_go && !s2_ack) lost_v <= 1'b1;
                end
                W_LOAD, W_BACK:                 // one packet back per cycle: to the one that the other side names, or to the first one that it has not taken
                    if (sent != (ws == W_BACK ? rel : p_got)) begin
                        sent <= sent - 1'b1;
                        s_b  <= s_b == 2'd0 ? 2'd2 : s_b - 2'd1;
                        s_r  <= s_r - 6'(s_b == 2'd0);
                    end else ws <= W_FETCH;
                W_FETCH: ws <= ending ? W_SHOW : W_IDLE;
                default:                        // W_SHOW
                    if (fin) begin
                        {sent, put_n, rel, w_b, s_b, w_r, s_r, ending} <= '0;
                        ws <= W_IDLE;
                    end else if (show_go) begin
                        if (!own) lost_v <= 1'b1;
                        sent   <= sent + 1'b1;
                        s_b    <= bank(s_b, 2'd1);
                        s_r    <= s_r + 6'(s_b == 2'd2);
                    end
            endcase
        end
    always_ff @(posedge clk) if (lost_free) lost_h <= busy ? sh : s2[H +: HDR_SEC];

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic armed;                                // assertions count from the first reset on, not on the random values before it
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    a_full:  assert property (@(posedge clk) disable iff (!rst_n || !armed) 8'(put_n - rel) <= DEPTH);
    a_under: assert property (@(posedge clk) disable iff (!rst_n || !armed) up |-> 8'(sent - p_taken) <= DEPTH);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
