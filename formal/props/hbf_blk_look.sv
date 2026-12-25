// hbf_blk_look: lost pages.
//
// The repaired file: every lost page of a block that exists goes into the list for the engine once, in order, with the right
// number of its block and page, unless eight wait there (`stream_check`); what the engine does with it is proven in hbf_blk_eng.
//
// The file before the repair (OLD_RTL) said by itself, in the next cycle, whether the block is given up with this page
// (ue_retire, answer 0x8), from a copy of the count that the engine writes some cycles later (1.10). One block fb is followed;
// the engine is a small model: after it has taken a page of fb from the list it writes the new count, at any time.
`default_nettype none
module blk_look_props import hbf_pkg::*, hbf_mgt_pkg::*; #(
    parameter int PL_LG = 2, parameter int BLK_LG = 1, parameter int LB_W = 2
) (
    input wire                          clk, rst_n,
    input wire [1:0]                    ue_valid,
    input wire [1:0][PAGE_W-1:0]        ue_page,
    input wire [1:0]                    uq_valid, uq_ready,
    input wire [1:0][LB_W+PL_LG-1:0]    uq_block,
    input wire [1:0][BLK_LG-1:0]        uq_page
`ifdef OLD_RTL
    , input wire [1:0]                  cfg_lost_limit, ue_retire, uq_retire, ueb_re,
    input wire [(1<<PL_LG)-1:0]         dry,
    input wire                          ue_we,
    input wire [LB_W+PL_LG-1:0]         ue_wa,
    input wire [2:0]                    ue_wd,
    input wire [1:0][LB_W+PL_LG-2:0]    ueb_ra,
    input wire [1:0][2:0]               ueb_rd
`else
    , input wire [1:0]                  room, q_v,              // the lists: a place is free; a page is on its way in
    input wire [1:0][BLK_LG+LB_W+PL_LG-1:0] q_d,
    input wire [1:0][3:0]               q_wp, q_rp,
    input wire [1:0][7:0][BLK_LG+LB_W+PL_LG-1:0] q_mem
`endif
);
    localparam int B_W = LB_W + PL_LG;
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        r_half: assume (!ue_page[0][0] && ue_page[1][0]);           // each core-die channel has every second plane
    end
`ifndef OLD_RTL
    for (genvar c = 0; c < 2; c++) begin : ch
        logic [PAGE_W-1:0] pg_q;
        logic              v_q, m_v;
        logic [15:0]       held, ahead;
        logic [B_W+BLK_LG-1:0] m_d;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) v_q <= 1'b0;
            else        v_q <= ue_valid[c] && (ue_page[c] >> (B_W + BLK_LG)) == '0;
        always_ff @(posedge clk) pg_q <= ue_page[c];
        stream_check #(.W(B_W + BLK_LG), .MAX(8)) u_list (
            .clk, .rst_n, .i_valid(v_q), .i_ready(room[c]), .i_data({pg_q[PL_LG +: BLK_LG], pg_q[PL_LG+BLK_LG +: LB_W], pg_q[PL_LG-1:0]}),
            .o_valid(uq_valid[c]), .o_ready(uq_ready[c]), .o_data({uq_page[c], uq_block[c]}),
            .held, .m_v, .ahead, .m_d);
        // helps the induction
        wire [2:0]         at = q_rp[c][2:0] + ahead[2:0];
        always @(posedge clk) if (seen && rst_n) begin
            h_in:   assert (v_q == q_v[c] && (!v_q || q_d[c] == {pg_q[PL_LG +: BLK_LG], pg_q[PL_LG+BLK_LG +: LB_W], pg_q[PL_LG-1:0]}));
            h_held: assert (16'(4'(q_wp[c] - q_rp[c])) == held);
            h_mark: assert (!m_v || q_mem[c][at] == m_d);
        end
    end
`else
    logic [B_W-1:0] fb, fb_open;
    wire            c = fb[0];                                      // its channel
    logic [2:0]     val, val_open, val_q;                           // copy of its entry in the RAM: {not at rest, lost pages}
    logic           re_q, told, busy, b_ret;
    logic [2:0]     n;                                              // lost pages, the ones before included
    logic           v_q;
    wire            hit  = ue_valid[c] && ue_page[c][PL_LG-1:0] == fb[PL_LG-1:0] && (ue_page[c] >> (PL_LG + BLK_LG)) == PAGE_W'(fb[PL_LG +: LB_W]);
    wire            pop  = uq_valid[c] && uq_ready[c] && uq_block[c] == fb;
    wire            back = ue_we && ue_wa == fb;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {re_q, told, busy, v_q} <= '0;
        else begin
            re_q <= ueb_re[c] && ueb_ra[c] == {fb[PL_LG +: LB_W], fb[PL_LG-1:1]};
            v_q  <= hit;
            told <= told || (v_q && ue_retire[c]);
            busy <= pop || (busy && !back);
        end
    always_ff @(posedge clk) begin
        if (!rst_n) {fb, val, n} <= {fb_open, 1'b0, val_open[1:0], 1'b0, val_open[1:0]};
        else begin
            if (back) val <= ue_wd;
            if (v_q && n != '1) n <= n + 1'b1;
        end
        val_q <= val;
        if (pop) b_ret <= uq_retire[c];
    end
    always @(posedge clk) begin
        r_ram:  assume (!re_q || ueb_rd[c] == val_q);
        r_eng:  assume (!back || (busy && ue_wd == (b_ret || val[2] ? 3'b100 : {1'b0, val[1:0] == 2'd3 ? 2'd3 : val[1:0] + 2'd1})));
        r_one:  assume (!(pop && busy));                            // one step at a time
        r_dry:  assume (dry[fb[PL_LG-1:0]] && cfg_lost_limit == 2'd2);
        r_few:  assume (!rst_n || !seen || n != '0 || val[1:0] == 2'd0);
        if (seen && rst_n) begin
            a_once:  assert (!(v_q && ue_retire[c]) || !told);                              // 0x8 is said once
            a_limit: assert (!v_q || told || !(n + 3'd1 >= 3'(cfg_lost_limit)) || ue_retire[c]);  // and with the page that reaches the limit
        end
    end
`endif
endmodule
`ifdef OLD_RTL
bind hbf_blk_look blk_look_props #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) u_props (.*);
`else
bind hbf_blk_look blk_look_props #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) u_props (
    .*, .room({ch[1].u_uq.i_ready, ch[0].u_uq.i_ready}), .q_v({ch[1].ue_v, ch[0].ue_v}),
    .q_d({ch[1].ue_pg, ch[1].ue_b, ch[0].ue_pg, ch[0].ue_b}), .q_wp({ch[1].u_uq.wp, ch[0].u_uq.wp}), .q_rp({ch[1].u_uq.rp, ch[0].u_uq.rp}),
    .q_mem({ch[1].u_uq.mem[7], ch[1].u_uq.mem[6], ch[1].u_uq.mem[5], ch[1].u_uq.mem[4], ch[1].u_uq.mem[3], ch[1].u_uq.mem[2], ch[1].u_uq.mem[1], ch[1].u_uq.mem[0],
            ch[0].u_uq.mem[7], ch[0].u_uq.mem[6], ch[0].u_uq.mem[5], ch[0].u_uq.mem[4], ch[0].u_uq.mem[3], ch[0].u_uq.mem[2], ch[0].u_uq.mem[1], ch[0].u_uq.mem[0]}));
`endif
`default_nettype wire
