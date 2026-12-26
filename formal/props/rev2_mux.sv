// fv23 of the outside review: can hbf_sbreg_mux give back, or hold, more credits than the PHY has? Every word is open, damaged or not.
// The PHY begins a packet only when it has a credit, and cuts what it has received by the opcode it has received, as ucie_sideband_rx does.
// With CUT_FREE its cut is open instead: a PHY that knows what was sent, not what came. That is the environment of the reviewer.
`default_nettype none
module rev2_mux import hbf_sbreg_pkg::*; (
    input wire        clk, rst_n, adp_on, vld, four_free, a_crd, x_pop_i, r_pl_cfg_crd, a_lp_cfg_vld, t_valid,
    input wire [31:0] word, a_lp_cfg,
    input wire [63:0] t_head, t_data
);
    logic        a_pl_cfg_crd, a_pl_cfg_vld, r_lp_cfg_vld, r_lp_cfg_crd, t_done, x_valid, x_bad;
    logic [31:0] a_pl_cfg, r_lp_cfg;
    logic [63:0] x_head, x_data;
    hbf_sbreg_mux u (.*, .a_lp_cfg_crd(a_crd), .r_pl_cfg(word), .r_pl_cfg_vld(vld), .x_pop(x_pop_i && x_valid));

`ifdef OLD_RTL
    wire       on = adp_on;
    wire [2:0] freed = 3'd0;
`else
    wire       on = u.on;
    wire [2:0] freed = u.freed;
`endif
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);

    // the PHY
    logic [2:0] held;                                           // packets handed over, or begun, whose credit has not come back
    logic [1:0] pn;                                             // word that comes next
    logic       four;                                           // the packet under way has four words
    wire        begins = vld && pn == 2'd0;
`ifdef CUT_FREE
    wire        len4 = four_free;
`else
    wire        len4 = sb_has_data(word[4:0]);
`endif
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin held <= '0; pn <= '0; four <= 1'b0; end
        else begin
            held <= held + 3'(begins) - 3'(r_lp_cfg_crd);
            if (vld) begin
                if (pn == 2'd0) four <= len4;
                pn <= pn == 2'd0 ? 2'd1 : pn == (four ? 2'd3 : 2'd1) ? 2'd0 : pn + 2'd1;
            end
        end
    always @(posedge clk) if (seen && rst_n) r_credit: assume (!(begins && held == 3'd4));

    // the adapter: it gives a credit back for each whole packet it has got, cut by its own table (the same one), any time later
    logic [2:0] a_has;
    logic [1:0] an;
    logic       a4, a_end, sent_last;
    assign a_end = a_pl_cfg_vld && an != 2'd0 && an == (a4 ? 2'd3 : 2'd1);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin a_has <= '0; an <= '0; a4 <= 1'b0; end
        else if (!on) begin a_has <= '0; an <= '0; end
        else begin
            a_has <= a_has + 3'(sent_last) - 3'(a_crd);          // a_cut: the adapter itself sees the same end
            if (a_pl_cfg_vld) begin
                if (an == 2'd0) a4 <= sb_has_data(a_pl_cfg[4:0]);
                an <= a_end ? 2'd0 : an + 2'd1;
            end
        end
    always @(posedge clk) if (seen && rst_n) r_pays: assume (!(a_crd && on && a_has == 3'd0));

    wire [2:0] stock = 3'(u.x_wp - u.x_rp);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) sent_last <= 1'b0;
        else        sent_last <= u.x_any && !u.mine && on && u.y_last;
    always @(posedge clk) if (seen && rst_n) begin
        // the two assertions of the RTL
        a_owed: assert (6'(stock) + 6'(u.owed) + 6'(freed) + 6'(u.give) <= 6'd4);
`ifndef OLD_RTL
        a_room: assert (!u.w_vld || stock < 3'd4);
        // no credit too many, and the books of the PHY and of the multiplexer agree in every cycle: none is lost either
`endif
        a_back: assert (!(r_lp_cfg_crd && held == 3'd0));
`ifndef OLD_RTL
        a_book: assert (6'(held) == 6'(stock) + 6'(pn != 2'd0) + 6'(u.x_last) + 6'(u.owed) + 6'(freed) + 6'(u.give) + 6'(r_lp_cfg_crd));
        // the adapter behind it sees whole packets
        a_cut:  assert (!on || a_end == (sent_last && a_pl_cfg_vld));
        // helping
        h_n:    assert (pn == (u.w_vld ? (u.x_last ? 2'd0 : u.x_n + 2'd1) : u.x_n));
        h_end:  assert (u.x_n == 2'd0 || u.x_end == (four ? 2'd3 : 2'd1));
        h_len:  assert (!(u.x_n == 2'd0 && u.w_vld) || four == sb_has_data(u.w[4:0]));
        h_held: assert (held <= 3'd4);
        h_long: assert ((u.x_n < 2'd2 || u.x_end == 2'd3) && (pn < 2'd2 || four));
        h_adp:  assert (!on || 6'(u.owed) == 6'(a_has) + 6'(sent_last));
`endif
        c_full: cover (held == 3'd4 && u.owed == 3'd2 && stock == 3'd1);
`ifndef OLD_RTL
        c_void: cover (x_bad);
`endif
        c_off:  cover (!on && freed >= 3'd2);
        c_two:  cover (on && a_has == 3'd2);
    end
endmodule
