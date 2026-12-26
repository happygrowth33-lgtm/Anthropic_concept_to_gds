// npu_hbm_end: the end of a strip's wires at the HBM port: the FIFOs that the senders in the strip count, and the
// order between ring writes and reads. Turns the links into the ports of eng_channel.
// Copies (chan_dma, which stands behind this block) use the same wires: their words from flash come between those of the ring and carry a mark; what they
// send to the flash goes up on the wires of the down results whenever these are free; the answers come down on eight wires of their own.
`default_nettype none
module npu_hbm_end import eng_pkg::*; #(
    parameter int HA_W   = 20,
    parameter int HAD_W  = HM_W,
    parameter int BUF_LG = 5                    // words of the store that may be on their way back
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // npu_strip, joint [1]
    input  wire                 hw_v,
    input  wire  [2047:0]       hw_d,
    input  wire  [327:0]        dm,             // {mark, cs, hr, rq, so}, see npu_edge_b
    output logic [3:0]          ul_v,           // four times the same
    output logic [2047:0]       hd_d,
    output logic [135:0]        um,             // {cu_k, hw, hr, rq, so credit, pd_v, pd_d}
    // chan_port
    output logic                fw_valid,       // hw_data is a word from flash for a copy; never together with hw_valid
    input  wire                 fw_ready,
    input  wire  [2:0]          cu_k,           // 0: nothing, see npu_rd_core
    input  wire  [127:0]        cu_d,
    output logic                cu_ready,       // the wires are free
    output logic [7:0]          cs,             // see npu_wr_back
    // HBM and store, see eng_channel
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [HAD_W-1:0]    hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [HAD_W-1:0]    hr_addr,
    input  wire                 hd_valid,
    input  wire  [2047:0]       hd_data,
    output logic                pw_valid,
    input  wire                 pw_ready,
    output logic [PS_W-1:0]     pw_addr,
    output logic [511:0]        pw_data,
    output logic                pr_valid,
    input  wire                 pr_ready,
    output logic [PS_W-1:0]     pr_addr,
    input  wire                 pd_valid,
    input  wire  [511:0]        pd_data,
    output logic                o_valid,
    input  wire                 o_ready,
    output logic [TOK_W-1:0]    o_token,
    output logic [GD_W+1:0]     o_index,
    output logic                o_last,
    output logic [7:0][31:0]    o_data
);
    logic             hw_credit, hr_v, hr_credit, hd_v, rq_v, rq_wr, rq_credit, pd_v, so_v, so_last, so_credit;
    logic [HM_W-1:0]  hr_a;
    logic [PS_W-1:0]  rq_a;
    logic [TOK_W-1:0] so_token;
    logic [GD_W+1:0]  so_index;
    logic [127:0]     rq_d, pd_d, so_d;
    assign {hr_v, hr_a, rq_v, rq_wr, rq_a, rq_d, so_v, so_last, so_token, so_index, so_d} = dm[1+HM_W + 2+PS_W+128 + 2+TOK_W+GD_W+2+128 - 1:0];
    logic [2:0]       cu_q;
    assign um   = {cu_q, hw_credit, hr_credit, rq_credit, so_credit, pd_v, pd_d};
    assign cs   = dm[326:319];
    assign ul_v = {4{hd_v}};

    // Ring: a read waits until HBM has taken all the words that were sent before it. They have come before it, or with it, so
    // those that still stand in the FIFO at that moment are the ones to wait for.
    logic [HA_W-1:0]        wa;
    logic [4:0]             n;                  // words of the ring in the FIFO
    logic [15:0][4:0]       first;              // for each place of a read: words still in front of it
    logic [3:0]             q_wp, q_rp;
    logic                   r_v, may, taken;
    logic [HM_W-1:0]        r_a;
    logic                   f_v, f_r, f_re, f_c, hw_m;      // the FIFO shows a word; it belongs to a copy
    logic [3:0]             f_wa, f_ra;
    logic [15:0]            mark;
    npu_link_rx #(.W(2048), .LG(4), .RAM(1)) u_hw (.clk, .rst_n, .v(hw_v), .d(hw_d), .credit(hw_credit), .o_valid(f_v), .o_ready(f_r), .o_data(hw_data));
    npu_ramfifo #(.LG(4)) u_mq (.clk, .rst_n, .put(hw_v), .waddr(f_wa), .re(f_re), .raddr(f_ra), .valid(), .ready(f_r));     // in step with the one in u_hw
    assign hw_m     = hw_v && dm[327];
    assign hw_valid = f_v && !f_c;
    assign fw_valid = f_v && f_c;
    assign f_r      = f_c ? fw_ready : hw_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            f_c  <= 1'b0;
            mark <= '0;
        end else begin
            if (hw_v) mark[f_wa] <= dm[327];
            if (f_re) f_c <= mark[f_ra];
        end
    npu_link_rx #(.W(HM_W), .LG(4)) u_hr (.clk, .rst_n, .v(hr_v), .d(hr_a), .credit(hr_credit), .o_valid(r_v), .o_ready(hr_ready && may), .o_data(r_a));
    assign hw_addr  = HAD_W'(wa);
    assign taken    = hw_valid && hw_ready;
    assign may      = first[q_rp] == '0;
    assign hr_valid = r_v && may;
    assign hr_addr  = r_a[HAD_W-1:0];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wa   <= '0;
            n    <= '0;
            q_wp <= '0;
            q_rp <= '0;
            hd_v <= 1'b0;
        end else begin
            if (taken) wa <= wa + 1'b1;
            n    <= n + 5'(hw_v && !hw_m) - 5'(taken);
            q_wp <= q_wp + 4'(hr_v);
            q_rp <= q_rp + 4'(hr_valid && hr_ready);
            hd_v <= hd_valid;
        end
    always_ff @(posedge clk) begin
        if (hd_valid) hd_d <= hd_data;
        for (int i = 0; i < 16; i++)
            if (hr_v && q_wp == 4'(i))           first[i] <= n + 5'(hw_v && !hw_m) - 5'(taken);
            else if (taken && first[i] != '0)    first[i] <= first[i] - 1'b1;
    end

    // store: words in four beats, requests between them, in the order they were sent
    logic            q_v, q_r, q_wr;
    logic [127:0]    q_d;
    logic [PS_W-1:0] q_a;
    logic [1:0]      wb;
    logic [2:0][127:0] part;
    npu_link_rx #(.W(1 + PS_W + 128), .LG(4), .RAM(1)) u_rq (.clk, .rst_n, .v(rq_v), .d({rq_wr, rq_a, rq_d}), .credit(rq_credit), .o_valid(q_v), .o_ready(q_r), .o_data({q_wr, q_a, q_d}));
    assign pw_valid = q_v && q_wr && wb == '1;
    assign pw_addr  = q_a;
    assign pw_data  = {q_d, part};
    assign pr_valid = q_v && !q_wr;
    assign pr_addr  = q_a;
    assign q_r      = q_wr ? wb != '1 || pw_ready : pr_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                  wb <= '0;
        else if (q_v && q_wr && q_r) wb <= wb + 1'b1;
    always_ff @(posedge clk) if (q_v && q_wr && wb != '1) part[wb] <= q_d;

    // words of the store on their way back: the reducer has a place for every one asked for
    logic              p_v, p_re;
    logic [BUF_LG-1:0] p_wa, p_ra;
    logic [511:0] p_d;
    logic [1:0]   pb;
    npu_ramfifo #(.LG(BUF_LG)) u_pq (.clk, .rst_n, .put(pd_valid), .waddr(p_wa), .re(p_re), .raddr(p_ra), .valid(p_v), .ready(pb == '1));
    ram_1r1w #(.AW(BUF_LG), .DW(512)) u_pd (.clk, .we(pd_valid), .waddr(p_wa), .wdata(pd_data), .re(p_re), .raddr(p_ra), .rdata(p_d));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pb   <= '0;
            pd_v <= 1'b0;
            cu_q <= '0;
        end else begin
            pb   <= pb + 2'(p_v);
            pd_v <= p_v;
            cu_q <= cu_ready ? cu_k : '0;
        end
    assign cu_ready = !p_v;                     // words of the store go first
    always_ff @(posedge clk) if (p_v || cu_k != '0) pd_d <= p_v ? p_d[pb*128 +: 128] : cu_d;

    // sums
    logic         s_v, sb;
    logic [127:0] s_d, s_low;
    npu_link_rx #(.W(1 + TOK_W + GD_W + 2 + 128), .LG(4), .RAM(1)) u_so (.clk, .rst_n, .v(so_v), .d({so_last, so_token, so_index, so_d}), .credit(so_credit),
        .o_valid(s_v), .o_ready(!sb || o_ready), .o_data({o_last, o_token, o_index, s_d}));
    assign o_valid = s_v && sb;
    assign o_data  = {s_d, s_low};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                       sb <= 1'b0;
        else if (s_v && (!sb || o_ready)) sb <= !sb;
    always_ff @(posedge clk) if (s_v && !sb) s_low <= s_d;
endmodule
`default_nettype wire
