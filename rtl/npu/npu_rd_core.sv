// npu_rd_core: the flash end of a channel on the compute die: four read lanes, and the band under them in which their 2,048
// wires move over to the 240 um beside the tile. One register there on the way down. Orders and the word that has been taken cross the whole
// width up to the lane at the other end, so they have a second one of their own in front of every lane.
// What copies write to the flash comes the same way, in words of 128 bits: 1 an address {lane 2, id, addr, len, user}, 4 .. 7 data for lane 0 .. 3, four
// words a beat, the low quarter first; 3 a question to npu_wr_back.
`default_nettype none
module npu_lc_reg (                             // a module, so that the synthesis does not make one out of the four
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [39:0]         i,              // {word taken, order valid, first page, pages of a lane}
    output logic [39:0]         o
);
    logic [1:0]  v;
    logic [37:0] d;
    assign o = {v, d};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) v <= '0;
        else        v <= i[39:38];
    always_ff @(posedge clk) if (i[38]) d <= i[37:0];
endmodule

module npu_wr_reg (                             // the same for what is written
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 v_i,
    input  wire  [128:0]        d_i,
    output logic                v_o,
    output logic [128:0]        d_o
);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) v_o <= 1'b0;
        else        v_o <= v_i;
    always_ff @(posedge clk) if (v_i) d_o <= d_i;
endmodule

module npu_rd_core #(
    parameter int BANK_LG = 5,
    parameter int SLOT_LG = 6,
    parameter int WIN     = 8
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // from the middle, the same for all lanes: {word taken, order valid, first page, pages of a lane}
    input  wire  [39:0]         lc,
    input  wire  [2:0]          cu_k,           // something for a copy, see above
    input  wire  [127:0]        cu_d,
    // HBF
    output logic [3:0]          ar_valid,
    input  wire  [3:0]          ar_ready,
    output logic [3:0][13:0]    ar_id,
    output logic [3:0][35:0]    ar_addr,
    output logic [3:0][7:0]     ar_len,
    output logic [3:0][8:0]     ar_user,
    input  wire  [3:0]          r_valid,
    input  wire  [3:0][13:0]    r_id,
    input  wire  [3:0][511:0]   r_data,
    input  wire  [3:0][8:0]     r_user,
    // to the middle
    output logic [3:0]          l_v,
    output logic [3:0][511:0]   l_d,
    output logic [3:0]          lb,             // places for orders given back
    output logic [7:0]          cs,             // for copies, see npu_wr_back
    // writes, see npu_host_wr
    output logic [3:0]          wr_v,
    output logic [3:0][128:0]   wr,
    input  wire  [3:0]          wb_v,
    input  wire  [3:0][25:0]    wb,
    input  wire  [3:0][1:0]     wr_free,
    output logic [3:0]          ev_v,           // lost pages and wishes for a refresh, see npu_link_events
    output logic [3:0][26:0]    ev
);
    logic [39:0]       b;
    logic [3:0][39:0]  c;
    logic [3:0]        e_v, e_credit;
    logic [3:0][511:0] e_d;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {l_v, lb} <= '0;
        else        {l_v, lb} <= {e_v, e_credit};
    always_ff @(posedge clk) for (int p = 0; p < 4; p++) if (e_v[p]) l_d[p] <= e_d[p];
    npu_lc_reg u_b (.clk, .rst_n, .i(lc), .o(b));
    logic [2:0]        w_k;
    logic [127:0]      w_d;
    logic [3:0]        w_v, b_v;
    logic [3:0][128:0] w;
    logic [3:0][25:0]  b_d;
    logic [3:0][1:0]   fr;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) w_k <= '0;
        else        w_k <= cu_k;
    always_ff @(posedge clk) if (cu_k != '0) w_d <= cu_d;
    npu_wr_back u_back (.clk, .rst_n, .ask(w_k == 3'd3), .b_v, .b(b_d), .fr, .ev_v, .ev, .cs);
    for (genvar p = 0; p < 4; p++) begin : lane
        npu_lc_reg u_c (.clk, .rst_n, .i(b), .o(c[p]));
        npu_wr_reg u_w (.clk, .rst_n, .v_i(w_k == 3'(4 + p) || w_k == 3'd1 && w_d[68:67] == 2'(p)), .d_i({!w_k[2], w_d}), .v_o(w_v[p]), .d_o(w[p]));
`ifdef HARD_MACROS
        npu_rd_lane u_lane (
`else
        npu_rd_lane #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .WIN(WIN)) u_lane (
`endif
            .clk, .rst_n, .lane_id(2'(p)), .cm_v(c[p][38]), .cm_page(c[p][37:16]), .cm_groups(c[p][15:0]), .cm_credit(e_credit[p]),
            .ar_valid(ar_valid[p]), .ar_ready(ar_ready[p]), .ar_id(ar_id[p]), .ar_addr(ar_addr[p]), .ar_len(ar_len[p]), .ar_user(ar_user[p]),
            .r_valid(r_valid[p]), .r_id(r_id[p]), .r_data(r_data[p]), .r_user(r_user[p]),
            .l_v(e_v[p]), .l_d(e_d[p]), .w_pop(c[p][39]), .ev_v(ev_v[p]), .ev(ev[p]),
            .wr_v_i(w_v[p]), .wr_i(w[p]), .wr_v_o(wr_v[p]), .wr_o(wr[p]), .b_v_i(wb_v[p]), .b_i(wb[p]), .wr_free_i(wr_free[p]), .b_v_o(b_v[p]), .b_o(b_d[p]), .wr_free_o(fr[p]));
    end
endmodule
`default_nettype wire
