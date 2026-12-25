// hbf_rd_xbar: the two 4 x 4 switches between the AXI ports and the plane groups.
//
// Planes are split over four groups by plane[1:0]. Port p of a host that interleaves
// 4 KiB pages over the ports only talks to group p; any other pattern works too, the
// ports then share the groups beat by beat, round robin.
//
// Questions: a port asks the directory of the group its page belongs to, one question
//   per port and per group and cycle; an invalidation goes first.
// Beats: a port reads 64 bytes of a page buffer, one per port and per group and cycle.
//   grant -> RAM read -> register behind the RAM -> register in the port
//
// The grants are combinational from the registers of the ports back to them. That is why
// this block has paths from inputs to outputs; it belongs between the ports and the page
// buffers and is no unit of its own in the layout.
`default_nettype none
module hbf_rd_xbar
    import hbf_pkg::*;
#(
    parameter int PL_LG = 7
) (
    input  wire                             clk,
    input  wire                             rst_n,

    // questions of the ports
    input  wire  [3:0]                      lq_valid,
    output logic [3:0]                      lq_ready,
    input  wire  [3:0][PAGE_W-1:0]          lq_page,
    input  wire  [3:0][2:0]                 lq_stage,
    input  wire  [3:0]                      lq_batch,
    input  wire                             inv_valid,      // forget the copy of inv_page
    input  wire  [PAGE_W-1:0]               inv_page,
    input  wire                             inv_block,      // every page of its block
    // to the directories
    output logic [3:0]                      l1_valid,
    output logic [3:0]                      l1_inv,
    output logic [3:0]                      l1_blk,         // it is for every page of the block; else 0
    output logic [3:0]                      lr_void,        // ports whose questions do not count at the moment
    output logic [3:0][1:0]                 l1_port,
    output logic [3:0][PAGE_W-3:0]          l1_page,        // {row, plane in the group}
    output logic [3:0][2:0]                 l1_stage,
    output logic [3:0]                      l1_batch,
    // answers of the directories, back to the ports
    input  wire  [3:0]                      la_valid,
    input  wire  [3:0]                      la_ok,
    input  wire  [3:0]                      la_e,
    input  wire  [3:0][1:0]                 la_port,
    output logic [3:0]                      lr_valid,
    output logic [3:0]                      lr_ok,
    output logic [3:0]                      lr_e,

    // beats wanted by the ports
    input  wire  [3:0]                      bq_valid,
    output logic [3:0]                      bq_ready,
    input  wire  [3:0][PL_LG:0]             bq_b,
    input  wire  [3:0][BEAT_W-1:0]          bq_beat,
    input  wire  [3:0]                      bq_last,
    // page buffers: per group one RAM for even and one for odd beats
    output logic [3:0][1:0]                 pb_re,
    output logic [3:0][PL_LG+3:0]           pb_raddr,
    input  wire  [3:0][1:0][513:0]          pb_rdata,       // {W_*, 64 bytes}
    // the directory adds what it knows about the page, one cycle later
    output logic [3:0]                      g1_valid,
    output logic [3:0][PL_LG-2:0]           g1_b,
    output logic [3:0]                      g1_last,
    input  wire  [3:0][6:0]                 g2_info,
    // answers to the ports
    output logic [3:0][511:0]               bd_data,
    output logic [3:0][1:0]                 bd_st,
    output logic [3:0][6:0]                 bd_info
);
    // ------------------------------------------------------------ questions
    logic                   iv, iv_blk;
    logic [PAGE_W-1:0]      iv_page;
    logic [3:0]             no;                 // the question of the port was refused
    logic [1:0][3:0]        no_q;
    logic [3:0]             q_any, q_go;
    logic [3:0][1:0]        q_idx;
    // Up to three younger questions of the port are on their way at that moment. They fall
    // away one after the other, and the port asks again.
    assign no      = lr_valid & ~lr_ok;
    assign lr_void = no | no_q[0] | no_q[1];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            iv   <= 1'b0;
            no_q <= '0;
        end else begin
            iv   <= inv_valid;
            no_q <= {no_q[0], no};
        end
    always_ff @(posedge clk) begin
        iv_page <= inv_page;
        iv_blk  <= inv_block;
    end

    for (genvar g = 0; g < 4; g++) begin : ask
        logic [3:0] rq;
        always_comb for (int p = 0; p < 4; p++) rq[p] = lq_valid[p] && lq_page[p][1:0] == 2'(g);
        hbf_rr #(.N(4)) u_rr (.clk, .rst_n, .req(rq), .any(q_any[g]), .idx(q_idx[g]), .done(q_go[g]), .done_idx(q_idx[g]));
        assign q_go[g] = q_any[g] && !(iv && iv_page[1:0] == 2'(g));
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                l1_valid[g] <= 1'b0;
                l1_inv[g]   <= 1'b0;
            end else begin
                l1_valid[g] <= q_go[g];
                l1_inv[g]   <= iv && iv_page[1:0] == 2'(g);
            end
        always_ff @(posedge clk) begin
            l1_blk[g]   <= iv && iv_blk && iv_page[1:0] == 2'(g);       // questions are compared page by page
            l1_port[g]  <= q_idx[g];
            l1_page[g]  <= iv && iv_page[1:0] == 2'(g) ? iv_page[PAGE_W-1:2] : lq_page[q_idx[g]][PAGE_W-1:2];
            l1_stage[g] <= lq_stage[q_idx[g]];
            l1_batch[g] <= lq_batch[q_idx[g]];
        end
    end

    // A port asks one group per cycle, so at most one of the four answers.
    always_comb begin
        lq_ready = '0;
        for (int g = 0; g < 4; g++)
            for (int p = 0; p < 4; p++) lq_ready[p] |= q_go[g] && q_idx[g] == 2'(p);
    end
    always_comb begin
        lr_valid = '0;
        lr_ok    = '0;
        lr_e     = '0;
        for (int g = 0; g < 4; g++)
            for (int p = 0; p < 4; p++) begin
                lr_valid[p] |= la_valid[g] && la_port[g] == 2'(p);
                lr_ok[p]    |= la_valid[g] && la_port[g] == 2'(p) && la_ok[g];
                lr_e[p]     |= la_valid[g] && la_port[g] == 2'(p) && la_e[g];
            end
    end

    // ------------------------------------------------------------ beats
    logic [3:0]             b_any;
    logic [3:0][1:0]        b_idx, r1_port, r2_port;
    logic [3:0]             r1_half, r2_v;
    logic [3:0][513:0]      r2_q;
    for (genvar g = 0; g < 4; g++) begin : rd
        logic [3:0] rq;
        always_comb for (int p = 0; p < 4; p++) rq[p] = bq_valid[p] && bq_b[p][PL_LG -: 2] == 2'(g);
        hbf_rr #(.N(4)) u_rr (.clk, .rst_n, .req(rq), .any(b_any[g]), .idx(b_idx[g]), .done(b_any[g]), .done_idx(b_idx[g]));
        assign pb_re[g]    = {b_any[g] && bq_beat[b_idx[g]][0], b_any[g] && !bq_beat[b_idx[g]][0]};
        assign pb_raddr[g] = {bq_b[b_idx[g]][PL_LG-2:0], bq_beat[b_idx[g]][BEAT_W-1:1]};
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                g1_valid[g] <= 1'b0;
                r2_v[g]     <= 1'b0;
            end else begin
                g1_valid[g] <= b_any[g];
                r2_v[g]     <= g1_valid[g];
            end
        always_ff @(posedge clk) begin
            r1_port[g] <= b_idx[g];
            r1_half[g] <= bq_beat[b_idx[g]][0];
            g1_b[g]    <= bq_b[b_idx[g]][PL_LG-2:0];
            g1_last[g] <= bq_last[b_idx[g]];
            r2_port[g] <= r1_port[g];
            if (g1_valid[g]) r2_q[g] <= pb_rdata[g][r1_half[g]];
        end
    end

    // A port reads one group per cycle, so at most one of the four is for it.
    always_comb begin
        bq_ready = '0;
        for (int g = 0; g < 4; g++)
            for (int p = 0; p < 4; p++) bq_ready[p] |= b_any[g] && b_idx[g] == 2'(p);
    end
    always_comb begin
        bd_data  = '0;
        bd_st    = '0;
        bd_info  = '0;
        for (int g = 0; g < 4; g++)
            for (int p = 0; p < 4; p++) begin
                bd_data[p]  |= {512{r2_v[g] && r2_port[g] == 2'(p)}} & r2_q[g][511:0];
                bd_st[p]    |= {2{r2_v[g] && r2_port[g] == 2'(p)}} & r2_q[g][513:512];
                bd_info[p]  |= {7{r2_v[g] && r2_port[g] == 2'(p)}} & g2_info[g];
            end
    end
endmodule
`default_nettype wire
