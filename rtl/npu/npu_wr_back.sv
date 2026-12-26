// npu_wr_back: what comes back for copies at the flash end of a strip: free places of the write ports, answers to written pages, lost pages.
// It goes to the DMA at the HBM end (chan_dma) on eight wires:
//   cs[3:0]  a beat of lane 3 .. 0 has left its place
//   cs[7:4]  messages in words of 4 bits, high bits first, without gaps; 0: nothing. The first word says what follows:
//      01ll  an address of lane ll has left its place
//      10ll  a page of lane ll has been answered: 3 words {000, plane 5, status 4}
//      11ll  a page of lane ll was lost while it was read: 7 words {00, status 4, page 22}. Those of the weights come as well, the DMA knows its own
//      0001  reply to a question: all pages that were lost before it have been told
//      0010  more pages were lost at once than there was room for
// Nothing can wait on the wires, the other end takes everything. Answers have their places here: a plane has at most one page under way.
`default_nettype none
module npu_wr_back (
    input  wire              clk,
    input  wire              rst_n,
    input  wire              ask,               // a question
    input  wire  [3:0]       b_v,               // {id 14, resp 3, user 9}
    input  wire  [3:0][25:0] b,
    input  wire  [3:0][1:0]  fr,                // {beat, address}
    input  wire  [3:0]       ev_v,              // {lost, status 4, page 22}
    input  wire  [3:0][26:0] ev,
    output logic [7:0]       cs
);
    logic [3:0]       a_v, a_r, l_v, l_r, l_put, l_room;
    logic [3:0][8:0]  a_d;
    logic [3:0][25:0] l_d;
    logic [3:0][1:0]  n_a;                      // addresses that have left and are not told yet
    logic [3:0]       n_ask;
    logic [2:0]       cnt;                      // words of this message still to come
    logic [27:0]      sh;
    logic             over, go_f, go_a, go_o, go_l, go_q;
    logic [1:0]       at, f_l, a_l, l_l;        // at: whose turn it is
    for (genvar p = 0; p < 4; p++) begin : lane
        logic room;
        eng_fifo #(.W(9), .LG(5)) u_a (.clk, .rst_n, .i_valid(b_v[p]), .i_ready(room), .i_data({b[p][16:12], b[p][5:2]}), .o_valid(a_v[p]), .o_ready(a_r[p]), .o_data(a_d[p]));
        assign l_put[p] = ev_v[p] && ev[p][26];
        eng_fifo #(.W(26), .LG(2)) u_l (.clk, .rst_n, .i_valid(l_put[p]), .i_ready(l_room[p]), .i_data(ev[p][25:0]), .o_valid(l_v[p]), .o_ready(l_r[p]), .o_data(l_d[p]));
`ifndef SYNTHESIS
        /* verilator lint_off SYNCASYNCNET */
        a_room: assert property (@(posedge clk) disable iff (!rst_n) b_v[p] |-> room);
        /* verilator lint_on SYNCASYNCNET */
`endif
    end
    always_comb begin
        f_l = '0; a_l = at; l_l = at;
        for (int p = 3; p >= 0; p--) begin
            if (n_a[p] != '0)        f_l = 2'(p);
            if (a_v[at + 2'(p)])     a_l = at + 2'(p);
            if (l_v[at + 2'(p)])     l_l = at + 2'(p);
        end
        go_f = cnt == '0 && n_a != '0;
        go_a = cnt == '0 && !go_f && a_v != '0;
        go_o = cnt == '0 && !go_f && !go_a && over;
        go_l = cnt == '0 && !go_f && !go_a && !over && l_v != '0;
        go_q = cnt == '0 && !go_f && !go_a && !over && l_v == '0 && n_ask != '0;
        a_r  = 4'(go_a) << a_l;
        l_r  = 4'(go_l) << l_l;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cs    <= '0;
            cnt   <= '0;
            n_a   <= '0;
            n_ask <= '0;
            over  <= 1'b0;
            at    <= '0;
        end else begin
            for (int p = 0; p < 4; p++) begin
                cs[p]  <= fr[p][1];
                n_a[p] <= n_a[p] + 2'(fr[p][0]) - 2'(go_f && f_l == 2'(p));
            end
            n_ask <= n_ask + 4'(ask) - 4'(go_q);
            over  <= (l_put & ~l_room) != '0 || (over && !go_o);
            at    <= at + 2'(go_a || go_l);
            cnt   <= go_a ? 3'd3 : go_l ? 3'd7 : cnt != '0 ? cnt - 1'b1 : '0;
            cs[7:4] <= cnt != '0 ? sh[27:24] : go_f ? {2'b01, f_l} : go_a ? {2'b10, a_l} : go_l ? {2'b11, l_l} : {2'b00, go_o, go_q};
        end
    always_ff @(posedge clk) sh <= go_a ? {3'd0, a_d[a_l], 16'd0} : go_l ? {2'd0, l_d[l_l]} : {sh[23:0], 4'd0};
endmodule
`default_nettype wire
