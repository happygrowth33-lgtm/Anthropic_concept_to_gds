// NEW-SB-1 of the outside review: can `want`, which changes while a vendor message goes out, make a packet whose halves do not fit?
// All pulses of the link state machine are open. The partner's side of the wire is modelled: it cuts the words into packets as they come.
`default_nettype none
module rev2_sb_props import ucie_adapter_pkg::*; (
    input wire        clk, rst_n, put_cap, put_want, r_lp_cfg_vld, r_pl_cfg_crd, want, busy,
    input wire [31:0] r_lp_cfg,
    input wire [2:0]  cur,
    input wire [1:0]  w,
    input wire        idle                                      // nothing waits and nothing is under way
);
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);

    // the PHY gives a credit back only for a packet that it has got
    logic [2:0] owed;                                           // packets sent without their credit, the one under way too
    logic       go;                                             // first word of a packet
    logic [1:0] n;                                              // number of the word at the pins
    logic       four;                                           // the packet under way brings data
    assign go = r_lp_cfg_vld && n == 2'd0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin owed <= '0; n <= '0; four <= 1'b0; end
        else begin
            owed <= owed + 3'(go) - 3'(r_pl_cfg_crd);
            if (r_lp_cfg_vld) begin
                n <= n + 2'd1;
                if (n == 2'd0) four <= sb_has_data(r_lp_cfg[4:0]);
                if (n == 2'd1 && !four) n <= 2'd0;
            end
        end
    always @(posedge clk) if (seen && rst_n) r_credit: assume (!r_pl_cfg_crd || owed != '0);

    // what the partner puts together
    logic [31:0] lo;
    logic [63:0] h, d;
    logic        l_told, any_told, sent, any_sent;              // the last put_want; WANT of the last vendor message
    logic        w1, w2, tq;
    always_ff @(posedge clk) begin
        if (r_lp_cfg_vld && n == 2'd0) lo <= r_lp_cfg;
        if (r_lp_cfg_vld && n == 2'd1) h  <= {r_lp_cfg, lo};
        if (r_lp_cfg_vld && n == 2'd2) d[31:0] <= r_lp_cfg;
    end
    wire [63:0] p = {r_lp_cfg, lo};                             // header, complete with the second word
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin l_told <= 1'b0; any_told <= 1'b0; sent <= 1'b0; any_sent <= 1'b0; w1 <= 1'b0; end
        else begin
            if (put_cap) begin l_told <= put_want; any_told <= 1'b1; end
            w1 <= l_told;                                       // what `want` said when the word at the pins was made
            if (r_lp_cfg_vld && n == 2'd1 && p[21:14] == SB_VENDOR) begin sent <= p[40 + SB_BIT_WANT]; any_sent <= 1'b1; end
        end

    localparam logic [15:0] NUM = 16'(1) << SB_BIT_NUMCRC;
    localparam logic [15:0] WNT = 16'(1) << SB_BIT_WANT;
    wire vendor = r_lp_cfg_vld && n == 2'd1 && p[21:14] == SB_VENDOR;
    always @(posedge clk) if (seen && rst_n) begin
        // every header is, bit for bit, one of the eight that exist; so its two halves always belong together and its parity is right
        a_whole:  assert (!(r_lp_cfg_vld && n == 2'd1) || p inside {
                      sb_header(SB_MSG, SB_VENDOR, SB_SUB_OURS, NUM, '0), sb_header(SB_MSG, SB_VENDOR, SB_SUB_OURS, NUM | WNT, '0),
                      sb_header(SB_MSG_DATA, SB_ADVCAP, SB_SUB_CAP, '0, CAP_NEEDED), sb_header(SB_MSG, SB_REQ, SB_SUB_ACTIVE, '0, '0),
`ifndef OLD_RTL
                      sb_header(SB_MSG, SB_RSP, SB_SUB_PMNAK, '0, '0), sb_header(SB_MSG, SB_PARITY_RSP, SB_SUB_PARITY_NAK, '0, '0),
`endif
                      sb_header(SB_MSG, SB_RSP, SB_SUB_ACTIVE, '0, '0), sb_header(SB_MSG, SB_RSP, SB_SUB_ACTIVE, SB_INFO_STALL, '0)});
        a_parity: assert (!(r_lp_cfg_vld && n == 2'd1) || ^p[62:0] == 1'b0);
        a_data:   assert (!(r_lp_cfg_vld && n == 2'd3) || {r_lp_cfg, d[31:0]} == CAP_NEEDED);
        // the first half is the same for both values of `want`
        a_half:   assert (!(r_lp_cfg_vld && n == 2'd0 && r_lp_cfg[21:14] == SB_VENDOR) ||
                          r_lp_cfg == 32'(sb_header(SB_MSG, SB_VENDOR, SB_SUB_OURS, '0, '0)));
        // the message says what held when its second word was made, not what held when it began
        a_newest: assert (!vendor || p[40 + SB_BIT_WANT] == w1);
        // and in the end the partner has the last word of the state machine
        a_last:   assert (!(idle && any_told) || (any_sent && sent == l_told));
        // helping
        h_owed:   assert (owed <= 3'd4);
        h_want:   assert (want == l_told);
        // what the reviewer saw: `want` moves between the halves of a vendor message
        c_moves:  cover (vendor && p[40 + SB_BIT_WANT] != w2);
        c_up:     cover (vendor && p[40 + SB_BIT_WANT] && !w2);
        c_down:   cover (vendor && !p[40 + SB_BIT_WANT] && w2);
        c_idle:   cover (idle && any_told && l_told);
    end
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) w2 <= 1'b0; else w2 <= w1;      // `want` when the first word was made
`ifdef THEIRS
    // the property of the reviewer (fv17), as an assertion: `want` stands still while a vendor message goes out
    logic bq, wq;
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) {bq, wq} <= '0; else begin bq <= busy && cur == 3'd0 && w == 2'd0; wq <= want; end
    always @(posedge clk) if (seen && rst_n) a_theirs: assert (!(bq && busy) || want == wq);
`endif
endmodule
bind ucie_adapter_sb rev2_sb_props u_props (.*, .cur(3'(cur)), .idle(due == '0 && !busy && !r_lp_cfg_vld && !put_cap));
