// npu_rd_lane: one of the four read lanes at the flash edge of a channel strip, with its page buffer of 256 KiB.
//
// The orders are the same for all lanes. Each lane has its own queue for them and gives its places back by itself, so no
// handshake runs across the strip. Words leave at the bottom, towards the middle of the strip.
//   AXI (top) -> register at the edge -> register in the middle -> page buffer -> register in the middle -> register at the bottom
// The lanes fill the width of the strip, so the writes of this port and their answers pass through it, see npu_host_wr.
`default_nettype none
module npu_rd_lane #(
    parameter int BANK_LG = 5,
    parameter int SLOT_LG = 6,
    parameter int WIN     = 8,
    parameter int DEPTH   = 64                  // words of the FIFO in the middle of the strip
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire  [1:0]   lane_id,               // constant
    // orders: first page, pages of this lane
    input  wire          cm_v,
    input  wire  [21:0]  cm_page,
    input  wire  [15:0]  cm_groups,
    output logic         cm_credit,
    // HBF, an AXI read port; r_ready is 1 at all times, because every page asked for has its place
    output logic         ar_valid,
    input  wire          ar_ready,
    output logic [13:0]  ar_id,
    output logic [35:0]  ar_addr,
    output logic [7:0]   ar_len,
    output logic [8:0]   ar_user,
    input  wire          r_valid,
    input  wire  [13:0]  r_id,
    input  wire  [511:0] r_data,
    input  wire  [8:0]   r_user,
    // words in order
    output logic         l_v,
    output logic [511:0] l_d,
    input  wire          w_pop,                 // one of them has left the FIFO there
    // writes, from the bottom to the top
    input  wire          wr_v_i,
    input  wire  [128:0] wr_i,                  // {address, 128 bits}
    output logic         wr_v_o,
    output logic [128:0] wr_o,
    // their answers {id, resp, user} and places, from the top to the bottom
    input  wire          b_v_i,
    input  wire  [25:0]  b_i,
    input  wire  [1:0]   wr_free_i,             // of an address, of a beat
    output logic         b_v_o,
    output logic [25:0]  b_o,
    output logic [1:0]   wr_free_o,
    // a page was lost, or its block wants a refresh: to the registers at the end of the link (npu_link_events)
    output logic         ev_v,
    output logic [26:0]  ev                     // {lost, status, page}
);
    logic               e_lost, e_refresh;
    logic [3:0]         e_code;
    logic [21:0]        e_page;
    logic               c_v, c_r, bwe, bre, pop;
    logic [21:0]        c_page;
    logic [15:0]        c_groups;
    logic [SLOT_LG+5:0] bwa, bra;
    logic [511:0]       bwd, brd;
    npu_link_rx #(.W(38), .LG(2)) u_cm (.clk, .rst_n, .v(cm_v), .d({cm_page, cm_groups}), .credit(cm_credit), .o_valid(c_v), .o_ready(c_r), .o_data({c_page, c_groups}));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) pop <= 1'b0;
        else        pop <= w_pop;
    hbf_rd_lane_ctl #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .WIN(WIN), .DEPTH(DEPTH)) u_ctl (
        .clk, .rst_n, .lane_id, .cfg_burst(1'b1), .cmd_valid(c_v), .cmd_ready(c_r),
        .cmd_page(c_page), .cmd_groups(c_groups), .cmd_grp_pages((SLOT_LG+1)'(1)), .cmd_replay(8'd1),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_id, .r_user,
        .buf_we(bwe), .buf_waddr(bwa), .buf_re(bre), .buf_raddr(bra), .w_pop(pop), .ev_fatal(e_lost), .ev_refresh(e_refresh), .ev_code(e_code), .ev_page(e_page));
    npu_pass #(.W(27), .N(2)) u_ev (.clk, .rst_n, .v_i(e_lost || e_refresh), .d_i({e_lost, e_code, e_page}), .v_o(ev_v), .d_o(ev));
    hbf_rd_lane_dp u_dp (.clk, .rst_n, .r_valid, .r_data, .buf_wdata(bwd), .buf_re(bre), .buf_rdata(brd), .l_valid(l_v), .l_data(l_d));
    npu_pass #(.W(129)) u_wr (.clk, .rst_n, .v_i(wr_v_i), .d_i(wr_i), .v_o(wr_v_o), .d_o(wr_o));
    npu_pass #(.W(26))  u_b  (.clk, .rst_n, .v_i(b_v_i), .d_i(b_i), .v_o(b_v_o), .d_o(b_o));
    for (genvar i = 0; i < 2; i++) begin : place
        npu_pass #(.W(1)) u_f (.clk, .rst_n, .v_i(wr_free_i[i]), .d_i(1'b0), .v_o(wr_free_o[i]), .d_o());
    end
    ram_1r1w #(.AW(SLOT_LG+6), .DW(512)) u_buf (.clk, .we(bwe), .waddr(bwa), .wdata(bwd), .re(bre), .raddr(bra), .rdata(brd));
endmodule
`default_nettype wire
