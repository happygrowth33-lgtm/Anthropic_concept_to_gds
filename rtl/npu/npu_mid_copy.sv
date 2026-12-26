// npu_mid_copy: what the middle of a strip does for copies between flash and HBM (chan_dma at the HBM end).
//
// Orders of whole groups come up the wires of the down results. They go to the lanes in one order with the parts of the experts: a copy takes the next
// place that is free, how often is decided in chan_dma. So the words come back among the weights, and here is counted whose they are: every group has
// a number, the one of a copy's first group is noted when its order leaves. Between an order and its words lie a sense of the flash and the way there
// and back, so there is time to look ahead over the orders in flight.
// Everything else that comes up (addresses and data for the flash) only gets a register. Without an order nothing here ever moves.
`default_nettype none
module npu_mid_copy #(
    parameter int CO_LG = 3                     // orders under way; chan_dma counts them
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // up from the HBM end, on to the flash end
    input  wire  [2:0]          cu_k_i,         // 0 nothing, 2 order {groups - 1, page}, others see npu_rd_core
    input  wire  [127:0]        cu_d_i,
    output logic [2:0]          cu_k_o,
    output logic [127:0]        cu_d_o,
    // orders for the lanes
    output logic                co_v,           // one stands here
    output logic [21:0]         co_page,
    output logic [2:0]          co_n,           // groups - 1
    input  wire                 co_go,
    input  wire                 fc_v,           // an order has left a cycle ago ...
    input  wire                 fc_c,           // ... for a copy
    input  wire  [15:0]         fc_n,           // its groups
    // words from the lanes
    input  wire                 i_go,
    output logic                cg              // the words of the group that comes now belong to a copy
);
    localparam int G_W = 20;                    // more groups than all the orders under way can name
    logic [2**CO_LG-1:0][21:0] q_a;             // page; once the order has left: number of its first group
    logic [2**CO_LG-1:0][2:0]  q_n;
    logic [CO_LG:0]      w, i, s, r;            // orders that came, stand at co, have left, are looked at
    logic [G_W-1:0]      ordered, group, group1, h_s;
    logic [5:0]          beat;
    logic                load, last, h_v, h_load, h_take, same, next, known;
    logic [2:0]          h_n, left;
    assign load   = i != w && (!co_v || co_go);
    assign h_load = r != s && !h_v;
    assign last   = i_go && beat == '1;
    assign h_take = known && (last ? next && !(cg && left != '0) : same && !cg);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cu_k_o  <= '0;
            co_v    <= 1'b0;
            h_v     <= 1'b0;
            {w, i, s, r} <= '0;
            ordered <= '0;
            group   <= '0;
            group1  <= G_W'(1);
            beat    <= '0;
            cg      <= 1'b0;
            {same, next, known} <= '0;
        end else begin
            cu_k_o <= cu_k_i == 3'd2 ? 3'd0 : cu_k_i;
            w      <= w + (CO_LG+1)'(cu_k_i == 3'd2);
            i      <= i + (CO_LG+1)'(load);
            co_v   <= load || (co_v && !co_go);
            s      <= s + (CO_LG+1)'(fc_v && fc_c);
            if (fc_v) ordered <= ordered + G_W'(fc_n);
            r      <= r + (CO_LG+1)'(h_load);
            h_v    <= h_load || (h_v && !h_take);
            beat   <= beat + 6'(i_go);
            if (last) begin
                group  <= group1;
                group1 <= group1 + 1'b1;
            end
            // two cycles after the group or the order that is looked at has changed these three are right; a group takes 64
            same  <= h_v && h_s == group;
            next  <= h_v && h_s == group1;
            known <= !(last || h_take || h_load);
            if (last)                cg <= cg && left != '0 || h_take;
            else if (h_take)         cg <= 1'b1;
        end
    always_ff @(posedge clk) begin
        if (cu_k_i != '0)  cu_d_o <= cu_d_i;
        if (cu_k_i == 3'd2) begin
            q_a[w[CO_LG-1:0]] <= cu_d_i[21:0];
            q_n[w[CO_LG-1:0]] <= cu_d_i[24:22];
        end
        if (load)          {co_page, co_n} <= {q_a[i[CO_LG-1:0]], q_n[i[CO_LG-1:0]]};
        if (fc_v && fc_c)  q_a[s[CO_LG-1:0]] <= 22'(ordered);
        if (h_load)        {h_s, h_n} <= {q_a[r[CO_LG-1:0]][G_W-1:0], q_n[r[CO_LG-1:0]]};
        if (h_take)        left <= h_n;
        else if (last && cg) left <= left - 1'b1;
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_place: assert property (@(posedge clk) disable iff (!rst_n) cu_k_i == 3'd2 |-> (CO_LG+1)'(w - r) <= (CO_LG+1)'(2**CO_LG));
    a_seen:  assert property (@(posedge clk) disable iff (!rst_n) i_go && !cg |-> !(h_v && h_s == group));      // no word of a copy goes to the staging
    a_mine:  assert property (@(posedge clk) disable iff (!rst_n) h_v |-> G_W'(h_s - group) < G_W'(1 << (G_W-1)));      // none has been missed
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
