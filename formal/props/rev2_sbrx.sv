// fv16 of the outside review and finding 3.2a: the receiver of the adapter's messages. Credits; and data that is taken for a message.
`default_nettype none
module rev2_sbrx import ucie_adapter_pkg::*; (
    input wire        clk, rst_n, vld, four_free, hit, more_free,
    input wire [31:0] word
);
    logic got_cap, cap_fits, got_own, own_num, got_want, got_req, got_rsp, got_wait, got_pm, got_parity, ev_bad, r_lp_cfg_vld, r_lp_cfg_crd;
    logic [31:0] r_lp_cfg;
`ifdef OLD_RTL
    logic got_num;
`endif
    ucie_adapter_sb u (.*, .put_cap(1'b0), .put_want(1'b0), .put_req(1'b0), .put_rsp(1'b0), .put_wait(1'b0),
`ifndef OLD_RTL
                       .put_pmnak(1'b0), .put_parnak(1'b0),
`endif
                       .r_pl_cfg_crd(1'b0), .r_pl_cfg(word), .r_pl_cfg_vld(vld));
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);

    logic half, data, header, plain;
    rev2_wire t (.*, .may_hit(1'b1), .has_data(sb_has_data(word[4:0])));

    // the PHY cuts by the received opcode; with CUT_FREE as it likes
    logic [2:0] held;
    logic [1:0] pn;
    logic       four;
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

    // of the packet that the receiver has just completed (u.done): its first group was a sound header; its last group was a sound header without data
    logic first_ok, last_plain, said, first_is, last_is, last_hit;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {first_ok, last_plain, said, first_is, last_is, last_hit} <= '0;
        else begin
            if (vld && u.n == 2'd1) {first_ok, first_is} <= {header, !data};
            if (vld && half) {last_plain, last_is, last_hit} <= {plain, !data, hit};
            said <= u.done && first_ok;
        end
    wire [31:0] low = u.n == 2'd1 ? u.h[31:0] : u.d[31:0];
    wire [63:0] end_g = u.full ? u.d : u.h;                     // the last group of the packet that is complete
    logic ev_seen;
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) ev_seen <= 1'b0; else ev_seen <= ev_seen || ev_bad;
`ifdef OLD_RTL
    wire got = got_cap || got_num || got_want || got_req || got_rsp || got_wait;
`else
    wire got = got_cap || got_own || got_want || got_req || got_rsp || got_wait || got_pm || got_parity;
`endif
    always @(posedge clk) if (seen && rst_n) begin
        a_back:  assert (!(r_lp_cfg_crd && held == 3'd0));                          // no credit more than packets were handed over
        a_book:  assert (6'(held) == 6'(pn != 2'd0) + 6'(u.done) + 6'(r_lp_cfg_crd));     // and none is lost
        a_true:  assert (!got || said);                                             // no message that was none
`ifndef OLD_RTL
        a_order: assert (!(u.done && last_plain) || u.sure);                        // behind a sound packet without data all is in order again
        // helping
        h_n:     assert (pn == u.n && half == u.n[0]);
        h_four:  assert (u.n == 2'd0 || (four == u.full && (u.n < 2'd2 || four)));
        h_held:  assert (held <= 3'd4);
        h_done:  assert (!u.done || (u.n == 2'd0 && !half));
        h_low:   assert (!half || (t.par == ^low && t.more_q == sb_has_data(low[4:0])));
        h_begin: assert (!(u.n == 2'd0 && !u.done && !u.doubt) || !data);
        h_one:   assert (!(u.n == 2'd1 && !u.doubt) || !data);
        h_first: assert (!((u.n[1] || u.done) && !u.doubt) || first_is);
        h_ok:    assert ((!(u.n[1] || u.done) || !first_is || first_ok == u.head_ok) && (!first_ok || first_is));
        h_two:   assert (!(u.n[1] && first_is && u.head_ok) || data);
        h_data:  assert (half || last_is || !data);
        h_last:  assert (!(u.done && last_is) || ((^end_g[62:0]) == last_hit && (last_hit || data == sb_has_data(end_g[4:0]))));
        h_whole: assert (!(u.done && first_is && u.head_ok) || !data);
        h_plain: assert (!last_plain || (last_is && !last_hit && (half || !data)));
        c_false: cover (u.done && u.head_ok && !first_ok && u.doubt && u.h[21:14] == SB_REQ && u.h[39:32] == SB_SUB_ACTIVE);   // data that read like Req.Active
        c_again: cover (got_req && u.doubt == 1'b0 && ev_seen);
`endif
    end
endmodule
