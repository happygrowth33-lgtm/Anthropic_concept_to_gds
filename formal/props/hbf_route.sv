// hbf_route with hbf_route_join: every answer that a port gives belongs to a command that this port has taken since the
// last flush (1.12), and to one with this ID.
//
// Port 0 is looked at. What the other ports do is open: run.py cuts the few signals through which they reach port 0.
// Environment: the cores and hbf_csr answer only commands that they have got and have not answered yet, in any order.
`default_nettype none
// the commands that are open, one count per ID
module open_cmds #(parameter int ID_W = 1) (
    input  wire                    clk, rst_n, clear, up, down,
    input  wire  [ID_W-1:0]        up_id, down_id,
    output logic [(1<<ID_W)-1:0]   has,
    output logic [(1<<ID_W)-1:0][4:0] n
);
    always_comb for (int i = 0; i < (1 << ID_W); i++) has[i] = n[i] != '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)     n <= '0;
        else if (clear) n <= '0;
        else for (int i = 0; i < (1 << ID_W); i++)
            n[i] <= n[i] + 5'(up && up_id == ID_W'(i)) - 5'(down && down_id == ID_W'(i));
endmodule

module route_props import hbf_pkg::*; (
    input wire                 clk, rst_n, flush, flushing,
    input wire [3:0]           ar_valid, ar_ready, r_valid, r_ready, r_last, aw_valid, aw_ready, b_valid, b_ready,
    input wire [3:0]           f_ar_valid, f_ar_ready, f_r_valid, f_r_ready, f_r_last, f_aw_valid, f_aw_ready, f_b_valid, f_b_ready,
    input wire [3:0]           m_ar_valid, m_ar_ready, m_r_valid, m_r_ready, m_r_last, m_aw_valid, m_aw_ready, m_b_valid, m_b_ready,
    input wire [3:0][ID_W-1:0] ar_id, r_id, aw_id, b_id, f_ar_id, f_r_id, f_aw_id, f_b_id, m_ar_id, m_r_id, m_aw_id, m_b_id
);
    localparam int IDS = 1 << ID_W;
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;

    logic [IDS-1:0]      h_r, h_b, c_r, c_b, a_r, a_b;          // the host, the cores, hbf_csr wait for an answer
    logic [IDS-1:0][4:0] hn_r, hn_b, cn_r, cn_b, an_r, an_b;
    open_cmds #(.ID_W(ID_W)) u_hr (.clk, .rst_n, .clear(flush), .has(h_r), .n(hn_r), .up(ar_valid[0] && ar_ready[0]), .up_id(ar_id[0]),
                                   .down(r_valid[0] && r_ready[0] && r_last[0]), .down_id(r_id[0]));
    open_cmds #(.ID_W(ID_W)) u_hb (.clk, .rst_n, .clear(flush), .has(h_b), .n(hn_b), .up(aw_valid[0] && aw_ready[0]), .up_id(aw_id[0]),
                                   .down(b_valid[0] && b_ready[0]), .down_id(b_id[0]));
    open_cmds #(.ID_W(ID_W)) u_cr (.clk, .rst_n, .clear(1'b0), .has(c_r), .n(cn_r), .up(f_ar_valid[0] && f_ar_ready[0]), .up_id(f_ar_id[0]),
                                   .down(f_r_valid[0] && f_r_ready[0] && f_r_last[0]), .down_id(f_r_id[0]));
    open_cmds #(.ID_W(ID_W)) u_cb (.clk, .rst_n, .clear(1'b0), .has(c_b), .n(cn_b), .up(f_aw_valid[0] && f_aw_ready[0]), .up_id(f_aw_id[0]),
                                   .down(f_b_valid[0] && f_b_ready[0]), .down_id(f_b_id[0]));
    open_cmds #(.ID_W(ID_W)) u_ar (.clk, .rst_n, .clear(1'b0), .has(a_r), .n(an_r), .up(m_ar_valid[0] && m_ar_ready[0]), .up_id(m_ar_id[0]),
                                   .down(m_r_valid[0] && m_r_ready[0] && m_r_last[0]), .down_id(m_r_id[0]));
    open_cmds #(.ID_W(ID_W)) u_ab (.clk, .rst_n, .clear(1'b0), .has(a_b), .n(an_b), .up(m_aw_valid[0] && m_aw_ready[0]), .up_id(m_aw_id[0]),
                                   .down(m_b_valid[0] && m_b_ready[0]), .down_id(m_b_id[0]));

    logic dirty;                                        // a flush came while an answer stood at the port
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) dirty <= 1'b0;
        else        dirty <= dirty || (flush && !flushing && r_valid[0] && !r_ready[0]);

    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        if (seen && rst_n) begin
            r_fr: assume (!f_r_valid[0] || c_r[f_r_id[0]]);
            r_fb: assume (!f_b_valid[0] || c_b[f_b_id[0]]);
            r_mr: assume (!m_r_valid[0] || a_r[m_r_id[0]]);
            r_mb: assume (!m_b_valid[0] || a_b[m_b_id[0]]);

            a_read:  assert (!r_valid[0] || h_r[r_id[0]]);
            a_write: assert (!b_valid[0] || h_b[b_id[0]]);
            a_shut:  assert (!flushing || (!r_valid[0] && !b_valid[0] && !ar_ready[0] && !aw_ready[0]));

            c_again: cover (dirty && r_valid[0] && r_ready[0]);
        end
    end
endmodule
bind hbf_route route_props u_props (.*);

`ifndef OLD_RTL
// Helps the induction: where the open commands of the host are. While nothing is flushed, the count of the host for every ID is
// the sum of what stands at the head of the port, is with the cores, with hbf_csr, is refused in here and has not left yet.
module route_help import hbf_pkg::*; #(parameter int CNT_W = 2) (
    input wire                      clk, rst_n, flushing, open,
    // reads
    input wire [1:0]                ar_wp, ar_rp, ro_wp, ro_rp,             // the two places of u_ar and of u_r
    input wire [1:0][ID_W-1:0]      ar_mid, ro_mid,
    input wire [1:0]                ar_mfl, ro_ml,                          // command for flash; last beat
    input wire                      lr_v, ar_pop, a_fl, a_ad,
    input wire [ID_W-1:0]           lr_id,
    input wire                      r_lc_v, r_lr_done, r_fr_done, r_ad_done, r_stick, r_fl_none, r_full,
    input wire [ID_W-1:0]           r_adr_id, r_aid,
    input wire [CNT_W-1:0]          r_n_fl,
    input wire [1:0]                r_am_v,
    input wire [1:0][ID_W-1:0]      r_am_id,
    // writes
    input wire [1:0]                aq_v, bo_wp, bo_rp,
    input wire [1:0][ID_W-1:0]      aq_id, bo_mid,
    input wire [1:0]                aq_fl,
    input wire [2:0]                d_wp, d_rp,
    input wire [3:0]                d_loc,                                  // entry of the list of bursts: refused in here
    input wire                      lb_v,
    input wire [ID_W-1:0]           lb_id,
    input wire                      b_lc_v, b_lb_done, b_fb_done, b_ad_done, b_stick, b_fl_none, b_full,
    input wire [ID_W-1:0]           b_adb_id,
    input wire [CNT_W-1:0]          b_n_fl,
    input wire [1:0]                b_am_v,
    input wire [1:0][ID_W-1:0]      b_am_id,
    input wire [2:0]                r_sel, b_sel,
    // counts of the checker
    input wire [(1<<ID_W)-1:0][4:0] hn_r, hn_b, cn_r, cn_b, an_r, an_b
);
    localparam int IDS = 1 << ID_W;
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;

    // a FIFO of two places: valid entries, the head first
    function automatic logic [1:0] fill(input logic [1:0] wp, input logic [1:0] rp);
        return wp - rp;
    endfunction
    function automatic logic [4:0] many(input logic [1:0] wp, input logic [1:0] rp, input logic [1:0] is);     // entries that are `is`
        logic [1:0] n;
        n = wp - rp;
        return 5'(n != 2'd0 && is[rp[0]]) + 5'(n == 2'd2 && is[!rp[0]]);
    endfunction

    logic [CNT_W-1:0] rn_q, bn_q;                       // the count one cycle ago: `full` is as old
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {rn_q, bn_q} <= '0;
        else        {rn_q, bn_q} <= {r_n_fl, b_n_fl};

    wire [2:0] d_n = d_wp - d_rp;
    logic [2:0] d_l;                                    // refused bursts whose data are still to come
    always_comb begin
        d_l = '0;
        for (int k = 0; k < 4; k++) if (3'(k) < d_n) d_l += 3'(d_loc[2'(d_rp + 3'(k))]);
    end
    logic [4:0] cr, cb;
    always_comb begin
        cr = '0;
        cb = '0;
        for (int i = 0; i < IDS; i++) begin
            cr += cn_r[i];
            cb += cn_b[i];
        end
    end
    wire       ar_v = ar_wp != ar_rp;
    wire       head_fl = ar_mfl[ar_rp[0]];
    wire [ID_W-1:0] head_id = ar_mid[ar_rp[0]];
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);
    always @(posedge clk) if (seen && rst_n) begin
        h_fifo:  assert (fill(ar_wp, ar_rp) <= 2'd2 && fill(ro_wp, ro_rp) <= 2'd2 && fill(bo_wp, bo_rp) <= 2'd2 && d_n <= 3'd4 && aq_v != 2'b10);
        h_open:  assert (!(open && flushing));
        h_sel:   assert (r_sel inside {3'b001, 3'b010, 3'b100} && b_sel inside {3'b001, 3'b010, 3'b100});
        // the counters of hbf_route_ord
        h_rn:    assert (5'(r_n_fl) == cr + 5'(r_fr_done) && r_fl_none == (r_n_fl == '0) && r_full == rn_q[CNT_W-1] && 3'(r_n_fl) <= 3'(rn_q) + 3'd1);
        h_bn:    assert (5'(b_n_fl) == cb + 5'(b_fb_done) && b_fl_none == (b_n_fl == '0) && b_full == bn_q[CNT_W-1] && 3'(b_n_fl) <= 3'(bn_q) + 3'd1);
        h_rlc:   assert (r_lc_v == (lr_v || r_lr_done) && !(lr_v && r_lr_done));
        h_blc:   assert (3'(b_lc_v) == d_l + 3'(lb_v) + 3'(b_lb_done));
        // an offer that stands
        h_rst:   assert (!r_stick || (ar_v && !r_lc_v && (head_fl ? r_n_fl != '1 : r_am_v != 2'b11 && !(r_am_v[0] && r_am_id[0] == head_id)
                                                                                  && !(r_am_v[1] && r_am_id[1] == head_id))));
        h_bst:   assert (!b_stick || (aq_v[0] && d_n != 3'd4 && !b_lc_v && (aq_fl[0] ? b_n_fl != '1 : b_am_v != 2'b11 && !(b_am_v[0] && b_am_id[0] == aq_id[0])
                                                                                  && !(b_am_v[1] && b_am_id[1] == aq_id[0]))));
        h_ram:   assert (r_am_v != 2'b11 || r_am_id[0] != r_am_id[1]);
        h_bam:   assert (b_am_v != 2'b11 || b_am_id[0] != b_am_id[1]);
        // beats that are not the last one of their burst: the command is still open behind them
        h_mid0:  assert (ro_wp == ro_rp || ro_ml[ro_rp[0]] || left(ro_mid[ro_rp[0]]) || (fill(ro_wp, ro_rp) == 2'd2 && ro_ml[!ro_rp[0]] && ro_mid[0] == ro_mid[1]));
        h_mid1:  assert (fill(ro_wp, ro_rp) != 2'd2 || ro_ml[!ro_rp[0]] || left(ro_mid[!ro_rp[0]]));
    end
    function automatic logic left(input logic [ID_W-1:0] id);
        return cn_r[id] != '0 || an_r[id] != '0 || (lr_v && lr_id == id);
    endfunction
    for (genvar i = 0; i < IDS; i++) begin : id
        wire [1:0] ar_is = {ar_mid[1] == ID_W'(i), ar_mid[0] == ID_W'(i)};
        wire [1:0] ro_is = {ro_mid[1] == ID_W'(i) && ro_ml[1], ro_mid[0] == ID_W'(i) && ro_ml[0]};
        wire [1:0] bo_is = {bo_mid[1] == ID_W'(i), bo_mid[0] == ID_W'(i)};
        wire [4:0] in_r  = many(ar_wp, ar_rp, ar_is) + cn_r[i] + an_r[i] + 5'(lr_v && lr_id == ID_W'(i)) + many(ro_wp, ro_rp, ro_is);
        wire [4:0] in_b  = 5'(aq_v[0] && aq_id[0] == ID_W'(i)) + 5'(aq_v[1] && aq_id[1] == ID_W'(i)) + cn_b[i] + an_b[i]
                         + 5'(b_lc_v && !b_lb_done && lb_id == ID_W'(i)) + many(bo_wp, bo_rp, bo_is);
        always @(posedge clk) if (seen && rst_n) begin
            h_r:   assert (hn_r[i] == (flushing ? 5'd0 : in_r));
            h_b:   assert (hn_b[i] == (flushing ? 5'd0 : in_b));
            h_ra:  assert (an_r[i] + 5'(r_ad_done && r_adr_id == ID_W'(i)) == 5'(r_am_v[0] && r_am_id[0] == ID_W'(i)) + 5'(r_am_v[1] && r_am_id[1] == ID_W'(i)));
            h_ba:  assert (an_b[i] + 5'(b_ad_done && b_adb_id == ID_W'(i)) == 5'(b_am_v[0] && b_am_id[0] == ID_W'(i)) + 5'(b_am_v[1] && b_am_id[1] == ID_W'(i)));
            h_big: assert (cn_r[i] <= 5'd3 && cn_b[i] <= 5'd3 && an_r[i] <= 5'd2 && an_b[i] <= 5'd2);
        end
    end
endmodule
bind hbf_route route_help #(.CNT_W(CNT_W)) u_help (
    .clk, .rst_n, .flushing, .open,
    .ar_wp(port[0].u_ar.wp), .ar_rp(port[0].u_ar.rp), .ro_wp(port[0].u_r.u_out.wp), .ro_rp(port[0].u_r.u_out.rp),
    .ar_mid({port[0].u_ar.mem[1][ID_W+ADDR_W+8+USER_W-1 -: ID_W], port[0].u_ar.mem[0][ID_W+ADDR_W+8+USER_W-1 -: ID_W]}),
    .ar_mfl({port[0].u_ar.mem[1][1:0] == 2'b00, port[0].u_ar.mem[0][1:0] == 2'b00}),
    .ro_mid({port[0].u_r.u_out.mem[1][R_W-1 -: ID_W], port[0].u_r.u_out.mem[0][R_W-1 -: ID_W]}),
    .ro_ml({port[0].u_r.u_out.mem[1][USER_W], port[0].u_r.u_out.mem[0][USER_W]}),
    .lr_v(port[0].lr_v), .ar_pop(port[0].ar_pop), .a_fl(port[0].a_fl), .a_ad(port[0].a_ad), .lr_id(port[0].lr_id),
    .r_lc_v(port[0].u_ar_ord.lc_v), .r_lr_done(port[0].lr_done), .r_fr_done(port[0].fr_done), .r_ad_done(port[0].ad_done),
    .r_stick(port[0].u_ar_ord.stick), .r_fl_none(port[0].u_ar_ord.fl_none), .r_full(port[0].u_ar_ord.full),
    .r_adr_id(port[0].adr_id), .r_aid(port[0].u_ar_ord.aid), .r_n_fl(port[0].u_ar_ord.n_fl), .r_am_v(port[0].u_ar_ord.am_v), .r_am_id(port[0].u_ar_ord.am_id),
    .aq_v(port[0].aq_v), .bo_wp(port[0].u_b.u_out.wp), .bo_rp(port[0].u_b.u_out.rp), .aq_id({port[0].aq[1].id, port[0].aq[0].id}),
    .bo_mid({port[0].u_b.u_out.mem[1][B_W-1 -: ID_W], port[0].u_b.u_out.mem[0][B_W-1 -: ID_W]}),
    .aq_fl({port[0].aq[1].user[1:0] == 2'b00, port[0].aq[0].user[1:0] == 2'b00}),
    .d_wp(port[0].u_dst.wp), .d_rp(port[0].u_dst.rp),
    .d_loc({port[0].u_dst.mem[3][9:8] == 2'd2, port[0].u_dst.mem[2][9:8] == 2'd2, port[0].u_dst.mem[1][9:8] == 2'd2, port[0].u_dst.mem[0][9:8] == 2'd2}),
    .lb_v(port[0].lb_v), .lb_id(port[0].lb_id), .b_lc_v(port[0].u_aw_ord.lc_v), .b_lb_done(port[0].lb_done), .b_fb_done(port[0].fb_done),
    .b_ad_done(port[0].adb_done), .b_stick(port[0].u_aw_ord.stick), .b_fl_none(port[0].u_aw_ord.fl_none), .b_full(port[0].u_aw_ord.full),
    .b_adb_id(port[0].adb_id), .b_n_fl(port[0].u_aw_ord.n_fl), .b_am_v(port[0].u_aw_ord.am_v), .b_am_id(port[0].u_aw_ord.am_id),
    .r_sel(port[0].u_r.sel), .b_sel(port[0].u_b.sel),
    .hn_r(u_props.hn_r), .hn_b(u_props.hn_b), .cn_r(u_props.cn_r), .cn_b(u_props.cn_b), .an_r(u_props.an_r), .an_b(u_props.an_b));
`endif
`default_nettype wire
