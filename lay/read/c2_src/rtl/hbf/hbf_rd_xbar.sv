// hbf_rd_xbar: the two 4 x 4 switches between the AXI ports and the plane groups.
//
// Planes are split over four groups by plane[1:0]. Port p of a host that interleaves
// 4 KiB pages over the ports only talks to group p; any other pattern works too, the
// ports then share the groups beat by beat, round robin.
//
// Questions: a port asks the directory of the group its page belongs to, one question
//   per port and per group and cycle; an invalidation goes first.
// Beats: a port reads 64 bytes of a page buffer, one per port and per group and cycle.
//   grant -> XA registers -> RAM read -> XQ registers -> register behind the RAM -> register in the port
// In the layout the page buffers fill a field of 1.3 mm below the ports, groups 0 and 1 in its upper half, 2 and 3
// in its lower half. XD cycles more for every beat: the address goes down through a register at the top of the field
// and one in its middle; the register behind the RAM of groups 2 and 3 can stand in the middle as well, so that the
// data need none more (XQ_LO > 0 puts more behind the RAM there). Every group gets the same number, so beats stay in order.
//
// The grants are combinational from the registers of the ports back to them. That is why
// this block has paths from inputs to outputs; it belongs between the ports and the page
// buffers and is no unit of its own in the layout.
`default_nettype none
module hbf_rd_xbar
    import hbf_pkg::*;
#(
    parameter int PL_LG = 7,
    parameter int XD    = 3,                    // registers more for a beat, 0 in the original
    parameter int XQ_LO = 1                     // of these behind the RAM in groups 2 and 3, the rest before it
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
    logic [3:0][3:0]        q_pick, q_go;       // [group][port]: next in turn; and it goes to the directory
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
        logic [PAGE_W-3:0]  m_page;             // of the port in turn
        logic [2:0]         m_stage;
        logic               m_batch;
        always_comb begin
            {m_page, m_stage, m_batch} = '0;
            for (int p = 0; p < 4; p++)
                {m_page, m_stage, m_batch} |= {(PAGE_W+2){q_pick[g][p]}} & {lq_page[p][PAGE_W-1:2], lq_stage[p], lq_batch[p]};
        end
        hbf_rd_pick4 u_rr (.clk, .rst_n, .req(rq), .pick(q_pick[g]), .done(q_go[g] != '0));
        assign q_go[g] = q_pick[g] & {4{!(iv && iv_page[1:0] == 2'(g))}};
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                l1_valid[g] <= 1'b0;
                l1_inv[g]   <= 1'b0;
            end else begin
                l1_valid[g] <= q_go[g] != '0;
                l1_inv[g]   <= iv && iv_page[1:0] == 2'(g);
            end
        always_ff @(posedge clk) begin
            l1_blk[g]   <= iv && iv_blk && iv_page[1:0] == 2'(g);       // questions are compared page by page
            l1_port[g]  <= {q_pick[g][3] || q_pick[g][2], q_pick[g][3] || q_pick[g][1]};
            l1_page[g]  <= iv && iv_page[1:0] == 2'(g) ? iv_page[PAGE_W-1:2] : m_page;
            l1_stage[g] <= m_stage;
            l1_batch[g] <= m_batch;
        end
    end

    // A port asks one group per cycle, so at most one of the four answers.
    always_comb begin
        lq_ready = '0;
        for (int g = 0; g < 4; g++)
            lq_ready |= q_go[g];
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
    // Selects of the wide multiplexers have a register of their own in each of the four columns of memories (129 bits of
    // the word each): 129 gates at one place in place of 514 across the whole core.
    localparam int COL = 129;
    logic [3:0][3:0]        b_pick;             // [group][port]: whose beat is read
    logic [3:0][3:0][3:0]   r2_s;               // [group][column][port]: the beat in r2_q is for this port
    logic [3:0][513:0]      r2_q;
    logic [3:0][6:0]        g2_late;            // g2_info, as late as the data
    for (genvar g = 0; g < 4; g++) begin : rd
        localparam int XQ = g >= 2 ? XQ_LO : 0;
        localparam int XA = XD - XQ;
        logic [3:0]         rq;
        logic [1:0]         re_g;
        logic [PL_LG+3:0]   ra_g;
        logic               qv;                 // the RAM answers in this cycle
        logic               qh_d;               // with the half that was asked for,
        logic [3:0]         qh;                 // one bit per column
        logic [513:0]       q_g;
        logic [XD+1:0]      v_d;                // grant, one cycle later each
        logic [XD+1:0][2:0] ph_d;               // {port, half}
        logic [PL_LG-2:0]   m_b;                // of the port in turn
        logic [BEAT_W-1:0]  m_beat;
        logic               m_last, m_any;
        logic [1:0]         m_idx;
        always_comb for (int p = 0; p < 4; p++) rq[p] = bq_valid[p] && bq_b[p][PL_LG -: 2] == 2'(g);
        hbf_rd_pick4 u_rr (.clk, .rst_n, .req(rq), .pick(b_pick[g]), .done(m_any));
        always_comb begin
            {m_b, m_beat, m_last} = '0;
            for (int p = 0; p < 4; p++)
                {m_b, m_beat, m_last} |= {(PL_LG+BEAT_W){b_pick[g][p]}} & {bq_b[p][PL_LG-2:0], bq_beat[p], bq_last[p]};
        end
        assign m_any = rq != '0;
        assign m_idx = {b_pick[g][3] || b_pick[g][2], b_pick[g][3] || b_pick[g][1]};
        assign re_g  = {m_any && m_beat[0], m_any && !m_beat[0]};
        assign ra_g  = {m_b, m_beat[BEAT_W-1:1]};
        // address and read enable on their way to the RAM: a0 at the top of the field, a1 in its middle
        if (XA == 0) begin : a_none
            assign pb_re[g]    = re_g;
            assign pb_raddr[g] = ra_g;
        end else begin : a_regs
            logic [XA-1:0][1:0]         re_q;
            logic [XA-1:0][PL_LG+3:0]   ra_q;
            always_ff @(posedge clk or negedge rst_n)
                if (!rst_n) re_q <= '0;
                else begin
                    re_q[0] <= re_g;
                    for (int k = 1; k < XA; k++) re_q[k] <= re_q[k-1];
                end
            always_ff @(posedge clk) begin
                ra_q[0] <= ra_g;
                for (int k = 1; k < XA; k++) ra_q[k] <= ra_q[k-1];
            end
            assign pb_re[g]    = re_q[XA-1];
            assign pb_raddr[g] = ra_q[XA-1];
        end
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                g1_valid[g] <= 1'b0;
                v_d         <= '0;
            end else begin
                g1_valid[g] <= m_any;
                v_d         <= {v_d[XD:0], m_any};
            end
        always_ff @(posedge clk) begin
            g1_b[g]    <= m_b;
            g1_last[g] <= m_last;
            ph_d       <= {ph_d[XD:0], m_idx, m_beat[0]};
        end
        assign qv = v_d[XA];                    // RAM read in the cycle before
        if (XA == 0) begin : h_now
            assign qh_d = m_beat[0];
        end else begin : h_late
            assign qh_d = ph_d[XA-1][0];
        end
        for (genvar c = 0; c < 4; c++) begin : col
            logic [3:0] to;
            always_comb for (int p = 0; p < 4; p++) to[p] = v_d[XD] && ph_d[XD][2:1] == 2'(p);
            hbf_rd_own #(.W(1)) u_h (.clk, .rst_n, .d(qh_d), .q(qh[c]));
            hbf_rd_own #(.W(4)) u_s (.clk, .rst_n, .d(to), .q(r2_s[g][c]));
        end
        logic [513:0]       q_ram;
        always_comb for (int i = 0; i < 514; i++) q_ram[i] = pb_rdata[g][qh[i / COL]][i];
        // data of the RAM on their way up: d1 in the middle of the field
        if (XQ == 0) begin : q_none
            assign q_g = q_ram;
        end else begin : q_regs
            logic [XQ-1:0][513:0] d_q;
            always_ff @(posedge clk) begin
                if (v_d[XA]) d_q[0] <= q_ram;
                for (int k = 1; k < XQ; k++) if (v_d[XA+k]) d_q[k] <= d_q[k-1];
            end
            assign q_g = d_q[XQ-1];
        end
        always_ff @(posedge clk) if (v_d[XD]) r2_q[g] <= q_g;
        // what the directory says about the page comes one cycle after g1, i.e. with v_d[1]
        if (XD == 0) begin : i_none
            assign g2_late[g] = g2_info[g];
        end else begin : i_regs
            logic [XD-1:0][6:0] i_q;
            always_ff @(posedge clk) begin
                i_q[0] <= g2_info[g];
                for (int k = 1; k < XD; k++) i_q[k] <= i_q[k-1];
            end
            assign g2_late[g] = i_q[XD-1];
        end
    end

    // A port reads one group per cycle, so at most one of the four is for it.
    always_comb begin
        bq_ready = '0;
        for (int g = 0; g < 4; g++)
            bq_ready |= b_pick[g];
    end
    always_comb begin
        bd_data  = '0;
        bd_st    = '0;
        bd_info  = '0;
        for (int g = 0; g < 4; g++)
            for (int p = 0; p < 4; p++) begin
                for (int i = 0; i < 512; i++) bd_data[p][i] |= r2_s[g][i / COL][p] & r2_q[g][i];
                bd_st[p]    |= {2{r2_s[g][512 / COL][p]}} & r2_q[g][513:512];
                bd_info[p]  |= {7{r2_s[g][512 / COL][p]}} & g2_late[g];
            end
    end
endmodule

// hbf_rd_pick4: hbf_rr for four requests, one bit per request in place of its number. The answer has to be back at a port in the cycle
// of its request, over up to 200 um each way.
module hbf_rd_pick4 (
    input  wire         clk,
    input  wire         rst_n,
    input  wire  [3:0]  req,
    output logic [3:0]  pick,                   // the first one behind the last that was served, else the first one
    input  wire         done                    // it has been served
);
    logic [3:0] behind, r;
    assign r    = req & behind;
    always_comb for (int i = 0; i < 4; i++) begin
        logic [3:0] below;
        below   = 4'((1 << i) - 1);
        pick[i] = (r[i] && (r & below) == '0) || (r == '0 && req[i] && (req & below) == '0);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)    behind <= '0;
        else if (done) behind <= {|pick[2:0], |pick[1:0], pick[0], 1'b0};
endmodule
`default_nettype wire
