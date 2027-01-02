// brg_srx: packets of the second plane that come from the other die, receiving side: flits -> three banks of 32 packets -> one packet per cycle into the mesh.
//
// The other side counts the places, so nothing that comes in can be without one. `far` is cleared here. An ACK for a word that a tile of this die has sent
// into the other one (what = 1) also tells brg_wtx that the place in its store is free (`back_*`).
// After `drop` the packets that are here still leave, then everything begins with bank 0 again, as in the other bridge; nothing new comes before that.
`default_nettype none
module brg_srx import brg_pkg::*, mesh_pkg::*, soc_rec_pkg::*; #(
    parameter int X_BR  = 9,
    parameter int Y_MID = Y_MID_DEF
) (
    input  wire               clk,
    input  wire               rst_n,
    // link
    input  wire               r_valid,
    input  wire  [BODY-1:0]   r_body,
    input  wire  [6:0]        r_mark,
    input  wire  [5:0]        r_num,
    input  wire               drop,
    output logic [7:0]        got,
    output logic [7:0]        taken,
    // one packet per cycle
    output wire               x_valid,
    input  wire               x_ready,
    output logic [SW-1:0]     x_d,
    output logic              back_v,
    output logic [9:0]        back_place,
    output wire               quiet,            // empty, and the last ACK has been told
    output logic [1:0]        err,              // pulses: numbers of the flits do not fit; a packet for the bridge of this die
    // RAMs: three times 32 x 634
    output wire  [2:0]        b_we,
    output wire  [2:0][4:0]   b_waddr,
    output wire  [2:0][SW-1:0] b_wdata,
    output wire  [2:0]        b_re,
    output wire  [2:0][4:0]   b_raddr,
    input  wire  [2:0][SW-1:0] b_rdata
);
    localparam int H = EXTRA_W + 512;
    logic [2:0]      in, bv, tk;
    logic [2:0][5:0] wp, rp;
    logic [1:0]      wb, rb, n_in;              // bank of the next packet that comes, that leaves; packets in this flit
    logic            fit;                       // they are in the banks behind the last one
    logic            fresh;                     // a new session: begin with bank 0 as soon as the banks are empty
    assign in   = r_valid ? r_mark[2:0] : 3'b000;
    assign n_in = 2'(in[0]) + 2'(in[1]) + 2'(in[2]);
    always_comb
        unique case (n_in)
            2'd1:    fit = in == 3'b001 << wb;
            2'd2:    fit = in == ~(wb == 2'd0 ? 3'b100 : 3'b001 << (wb - 2'd1));
            default: fit = 1'b1;
        endcase
    for (genvar b = 0; b < 3; b++) begin : g_b
        assign b_we[b]    = in[b];
        assign b_waddr[b] = wp[b][4:0];
        assign b_wdata[b] = r_body[SW*b +: SW];
        assign b_re[b]    = (!bv[b] || tk[b]) && rp[b] != wp[b];
        assign b_raddr[b] = rp[b][4:0];
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {wp[b], rp[b], bv[b]} <= '0;
            else if (fresh && quiet) {wp[b], rp[b], bv[b]} <= '0;
            else begin
                wp[b] <= wp[b] + 6'(in[b]);
                rp[b] <= rp[b] + 6'(b_re[b]);
                bv[b] <= b_re[b] || (bv[b] && !tk[b]);
            end
    end

    // ------------------------------------------------------------ the packets leave in the order of their numbers
    logic               go, here, is_ack;
    logic [SW-1:0]      d;
    logic [HDR_SEC-1:0] h;
    logic [24:0]        a;
    logic [2:0]         tx;                     // column - 1 and row of the tile that gets the ACK
    logic [1:0]         ty;
    logic               south;
    assign go      = bv[rb] && (x_ready || here);
    assign tk      = go ? 3'b001 << rb : 3'b000;
    assign d       = b_rdata[rb];
    assign h       = d[H +: HDR_SEC];
    assign a       = h[HDR_ADDR_LSB +: HDR_ADDR_W];
    assign here    = h[HDR_XM_LSB + X_BR];      // the program of the other die has nothing to look for in the bridge of this one
    assign is_ack  = h[HDR_KIND_LSB +: HDR_KIND_W] == 4'(KIND_ACK) && a[A_ACK_WHAT_LSB +: A_ACK_WHAT_W] == 2'd1;
    assign x_valid = bv[rb] && !here;
    always_comb begin
        tx = '0; ty = '0; south = 1'b0;
        for (int x = 1; x < 9; x++) if (h[HDR_XM_LSB + x]) tx |= 3'(x - 1);
        for (int i = 0; i < 4; i++) begin
            if (h[HDR_YM_LSB + 1 + i]) ty |= 2'(i);
            if (h[HDR_YM_LSB + Y_MID + 2 + i]) begin ty |= 2'(i); south = 1'b1; end
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {wb, rb, got, taken, back_v, back_place, err, fresh} <= '0;
        end else begin
            wb    <= 2'((3'(wb) + 3'(n_in)) % 3'd3);
            if (go) rb <= rb == 2'd2 ? 2'd0 : rb + 2'd1;
            if (fresh && quiet) {wb, rb} <= '0;
            fresh <= drop || (fresh && !quiet);
            got   <= drop ? '0 : got + 8'(n_in);
            taken <= drop ? taken - got + 8'(go) : taken + 8'(go);
            back_v     <= go && is_ack && !here;
            back_place <= h[HDR_YM_LSB + Y_MID] ? {1'b1, tx, a[A_ACK_PLACE_LSB +: 6]} : {2'b00, south, ty, tx, a[A_ACK_PLACE_LSB +: 2]};
            err        <= {go && here, r_valid && (!fit || (n_in != '0 && r_num != got[5:0]))};
        end
    always_comb begin
        x_d = d;
        x_d[H + HDR_FAR_LSB] = 1'b0;
    end
    assign quiet = bv == '0 && rp == wp && !back_v;
endmodule
`default_nettype wire
