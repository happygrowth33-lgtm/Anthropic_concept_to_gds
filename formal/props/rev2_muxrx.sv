// Finding 3.2b of the outside review: data that are taken for a packet, in hbf_sbreg_mux. The words are open (rev2_wire says what they are in truth).
// One header at a time is damaged, so that its parity shows it: the next one only after the multiplexer has found the order again.
`default_nettype none
module rev2_muxrx import hbf_sbreg_pkg::*; (
    input wire        clk, rst_n, adp_on, r_pl_cfg_vld, a_lp_cfg_crd, x_pop_i, r_pl_cfg_crd, a_lp_cfg_vld, t_valid, hit, more_free,
    input wire [31:0] r_pl_cfg, a_lp_cfg,
    input wire [63:0] t_head, t_data
);
    logic        a_pl_cfg_crd, a_pl_cfg_vld, r_lp_cfg_vld, r_lp_cfg_crd, t_done, x_valid, x_bad;
    logic [31:0] a_pl_cfg, r_lp_cfg;
    logic [63:0] x_head, x_data;
    hbf_sbreg_mux u (.*, .x_pop(x_pop_i && x_valid));
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);

    wire [2:0] stock = 3'(u.x_wp - u.x_rp);
    always @(posedge clk) if (seen && rst_n) r_room: assume (!u.w_vld || stock < 3'd4);     // shown in rev2_mux for a PHY that keeps to its credits

    logic half, data, header, plain, trouble;
    rev2_wire t (.clk, .rst_n, .vld(u.w_vld), .hit, .more_free, .may_hit(!trouble), .word(u.w), .has_data(sb_has_data(u.w[4:0])), .half, .data, .header, .plain);

    logic       first_ok, first_is, last_is;                    // the first group of the packet under way: a sound header; a header
    logic [3:0] tag;                                            // by place: its first group was a sound header
    wire        now_ok = u.x_n == 2'd1 ? header : first_ok;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {first_ok, first_is, last_is, trouble, tag} <= '0;
        else begin
            if (u.w_vld && u.x_n == 2'd1) {first_ok, first_is} <= {header, !data};
            if (u.w_vld && half) last_is <= !data;
            if (u.x_last) tag[u.x_wp[1:0]] <= now_ok;
            trouble <= hit || (trouble && !(u.x_last && u.sure));
        end
    logic [3:0] here;                                           // places in use
    always_comb for (int i = 0; i < 4; i++) here[i] = 3'(2'(2'(i) - u.x_rp[1:0])) < stock;
    logic bad_seen;
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) bad_seen <= 1'b0; else bad_seen <= bad_seen || x_bad;
    always @(posedge clk) if (seen && rst_n) begin
        // whatever is handed on, to the registers or to the adapter, is a packet that was sent, with the header as it was sent
        a_true:  assert (!u.x_any || tag[u.x_rp[1:0]]);
        a_order: assert (!(u.x_last && plain) || u.sure);       // behind a sound packet without data all is in order again
        // helping
        h_tag:   assert ((here & ~u.x_void & ~tag) == '0);
        h_stock: assert (stock <= 3'd4);
        h_half:  assert (half == u.x_n[0] && (u.x_n < 2'd2 || u.x_end == 2'd3) && (u.x_n == 2'd0 || u.x_end[0]));
        h_low:   assert (!half || (t.par == u.par && t.more_q == u.more));
        h_begin: assert (!(u.x_n == 2'd0 && !u.doubt) || !data);
        h_one:   assert (!(u.x_n == 2'd1 && !u.doubt) || !data);
        h_len:   assert (u.x_n != 2'd1 || u.x_end == (u.more ? 2'd3 : 2'd1));
        h_first: assert (!(u.x_n[1] && !u.doubt) || first_is);
        h_hurt:  assert ((!(u.x_n[1] && first_is) || first_ok == !u.hurt) && (!first_ok || first_is || !u.x_n[1]));
        h_two:   assert (!(u.x_n[1] && first_is && !u.hurt) || data);
        h_data:  assert (half || last_is || !data);
        h_alt:   assert (!(u.x_n[1] && !first_is) || !data);
        h_calm:  assert (trouble || (!u.doubt && (u.x_n[1] ? first_ok : !data)));
        c_false: cover (bad_seen && u.x_last && u.fine && u.doubt && !now_ok && !u.proof);   // data that look like a packet, thrown away
        c_proof: cover (u.x_last && u.doubt && u.proof && u.fine);      // order found again by data of 32 bits
        c_again: cover (bad_seen && x_valid && !trouble);
    end
endmodule
