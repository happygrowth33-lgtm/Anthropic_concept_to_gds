// npu_rd_core: the flash end of a channel on the compute die: four read lanes, and the band under them in which their 2,048
// wires move over to the 240 um beside the tile. One register there on the way down. Orders and the word that has been taken cross the whole
// width up to the lane at the other end, so they have a second one of their own in front of every lane.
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

module npu_rd_core #(
    parameter int BANK_LG = 5,
    parameter int SLOT_LG = 6,
    parameter int WIN     = 8
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // from the middle, the same for all lanes: {word taken, order valid, first page, pages of a lane}
    input  wire  [39:0]         lc,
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
    // writes: the wires are there, but nothing in the strip writes to flash yet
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
    for (genvar p = 0; p < 4; p++) begin : lane
        npu_lc_reg u_c (.clk, .rst_n, .i(b), .o(c[p]));
`ifdef HARD_MACROS
        npu_rd_lane u_lane (
`else
        npu_rd_lane #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .WIN(WIN)) u_lane (
`endif
            .clk, .rst_n, .lane_id(2'(p)), .cm_v(c[p][38]), .cm_page(c[p][37:16]), .cm_groups(c[p][15:0]), .cm_credit(e_credit[p]),
            .ar_valid(ar_valid[p]), .ar_ready(ar_ready[p]), .ar_id(ar_id[p]), .ar_addr(ar_addr[p]), .ar_len(ar_len[p]), .ar_user(ar_user[p]),
            .r_valid(r_valid[p]), .r_id(r_id[p]), .r_data(r_data[p]), .r_user(r_user[p]),
            .l_v(e_v[p]), .l_d(e_d[p]), .w_pop(c[p][39]), .ev_v(ev_v[p]), .ev(ev[p]),
            .wr_v_i(1'b0), .wr_i('0), .wr_v_o(wr_v[p]), .wr_o(wr[p]), .b_v_i(wb_v[p]), .b_i(wb[p]), .wr_free_i(wr_free[p]), .b_v_o(), .b_o(), .wr_free_o());
    end
endmodule
`default_nettype wire
