// own_port: the place where the unit of a tile meets a router, one clock on both sides.
// Into the network: a queue of DEPTH words, so that the way of a word is found from registers and not from the wires of the unit; 3 words are enough for
// a word per cycle. Out of it: a register. Nothing can stop a word there, because every word has its place at the target before it is sent.
`default_nettype none
module own_port #(
    parameter int W     = 132,
    parameter int HW    = 68,
    parameter int DEPTH = 3,
    parameter int SLICE = 128
) (
    input  wire             clk,
    input  wire             rst_n,
    // the unit
    input  wire             mi_valid,
    output logic            mi_ready,           // a register
    input  wire  [W-1:0]    mi_d,
    output logic            mo_valid,
    output wire  [W-1:0]    mo_d,
    // the router
    output logic            a_valid,
    output wire  [HW-1:0]   a_h,
    input  wire             r_pop,
    output wire  [W-1:0]    r_d,
    input  wire             o_valid,
    input  wire  [W-1:0]    o_d
);
    localparam int D = W - HW;
    localparam int NW = $clog2(DEPTH + 1);
    logic [DEPTH-1:0] wp, wa, ra;               // place of the next word, of the one that arrives, of the head; one hot
    logic [NW-1:0]    n, n_n;
    wire              push = mi_valid & mi_ready;
    assign n_n = n + NW'(push) - NW'(r_pop);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wp       <= DEPTH'(1);
            wa       <= DEPTH'(1);
            ra       <= DEPTH'(1);
            n        <= '0;
            mi_ready <= 1'b0;
            a_valid  <= 1'b0;
            mo_valid <= 1'b0;
        end else begin
            if (push)    wp <= {wp[DEPTH-2:0], wp[DEPTH-1]};
            if (a_valid) wa <= {wa[DEPTH-2:0], wa[DEPTH-1]};
            if (r_pop)   ra <= {ra[DEPTH-2:0], ra[DEPTH-1]};
            n        <= n_n;
            mi_ready <= n_n != NW'(DEPTH);
            a_valid  <= push;
            mo_valid <= o_valid;
        end
    wire [DEPTH-1:0] we = {DEPTH{push}} & wp;
    link_in  #(.B(HW), .DEPTH(DEPTH), .LOOK(1'b1)) u_hi (.li_clk(clk), .we, .li_d(mi_d[D +: HW]), .rsel(ra), .r_d(r_d[D +: HW]), .asel(wa), .a_d(a_h));
    link_out #(.B(HW), .OQ(1)) u_ho (.clk, .load(o_valid), .shift(1'b0), .t_d(o_d[D +: HW]), .lo_d(mo_d[D +: HW]));
    for (genvar i = 0; i < D; i += SLICE) begin : g_s
        localparam int B = D - i < SLICE ? D - i : SLICE;
        link_in  #(.B(B), .DEPTH(DEPTH)) u_i (.li_clk(clk), .we, .li_d(mi_d[i +: B]), .rsel(ra), .r_d(r_d[i +: B]), .asel('0), .a_d());
        link_out #(.B(B), .OQ(1)) u_o (.clk, .load(o_valid), .shift(1'b0), .t_d(o_d[i +: B]), .lo_d(mo_d[i +: B]));
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_room: assert property (@(posedge clk) disable iff (!rst_n) push |-> n < NW'(DEPTH)) else $error("own_port: queue overflows");
    a_pop:  assert property (@(posedge clk) disable iff (!rst_n) r_pop |-> n != '0) else $error("own_port: pop without a word");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
