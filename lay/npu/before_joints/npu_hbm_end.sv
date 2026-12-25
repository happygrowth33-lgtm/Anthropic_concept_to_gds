// npu_hbm_end: the end of a strip's wires at the HBM port: the FIFOs that the senders in the strip count, and the
// order between ring writes and reads. Turns the links into the ports of eng_channel.
`default_nettype none
module npu_hbm_end import eng_pkg::*; #(
    parameter int HA_W   = 20,
    parameter int HAD_W  = HM_W,
    parameter int BUF_LG = 5                    // words of the store that may be on their way back
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 hw_v,
    input  wire  [2047:0]       hw_d,
    output logic                hw_credit,
    input  wire                 hr_v,
    input  wire  [HM_W-1:0]     hr_a,
    output logic                hr_credit,
    output logic                hd_v,
    output logic [2047:0]       hd_d,
    input  wire                 rq_v,
    input  wire                 rq_wr,
    input  wire  [PS_W-1:0]     rq_a,
    input  wire  [127:0]        rq_d,
    output logic                rq_credit,
    output logic                pd_v,
    output logic [127:0]        pd_d,
    input  wire                 so_v,
    input  wire                 so_last,
    input  wire  [TOK_W-1:0]    so_token,
    input  wire  [GD_W+1:0]     so_index,
    input  wire  [127:0]        so_d,
    output logic                so_credit,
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
    // Ring: a read waits until HBM has taken all the words that were sent before it. They have come before it, or with it, so
    // those that still stand in the FIFO at that moment are the ones to wait for.
    logic [HA_W-1:0]        wa;
    logic [4:0]             n;                  // words in the FIFO
    logic [15:0][4:0]       first;              // for each place of a read: words still in front of it
    logic [3:0]             q_wp, q_rp;
    logic                   r_v, may, taken;
    logic [HM_W-1:0]        r_a;
    npu_link_rx #(.W(2048), .LG(4)) u_hw (.clk, .rst_n, .v(hw_v), .d(hw_d), .credit(hw_credit), .o_valid(hw_valid), .o_ready(hw_ready), .o_data(hw_data));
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
            n    <= n + 5'(hw_v) - 5'(taken);
            q_wp <= q_wp + 4'(hr_v);
            q_rp <= q_rp + 4'(hr_valid && hr_ready);
            hd_v <= hd_valid;
        end
    always_ff @(posedge clk) begin
        if (hd_valid) hd_d <= hd_data;
        for (int i = 0; i < 16; i++)
            if (hr_v && q_wp == 4'(i))           first[i] <= n + 5'(hw_v) - 5'(taken);
            else if (taken && first[i] != '0)    first[i] <= first[i] - 1'b1;
    end

    // store: words in four beats, requests between them, in the order they were sent
    logic            q_v, q_r, q_wr;
    logic [127:0]    q_d;
    logic [PS_W-1:0] q_a;
    logic [1:0]      wb;
    logic [2:0][127:0] part;
    npu_link_rx #(.W(1 + PS_W + 128), .LG(4)) u_rq (.clk, .rst_n, .v(rq_v), .d({rq_wr, rq_a, rq_d}), .credit(rq_credit), .o_valid(q_v), .o_ready(q_r), .o_data({q_wr, q_a, q_d}));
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
    logic         p_v, room;
    logic [511:0] p_d;
    logic [1:0]   pb;
    eng_fifo #(.W(512), .LG(BUF_LG)) u_pd (.clk, .rst_n, .i_valid(pd_valid), .i_ready(room), .i_data(pd_data), .o_valid(p_v), .o_ready(pb == '1), .o_data(p_d));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pb   <= '0;
            pd_v <= 1'b0;
        end else begin
            pb   <= pb + 2'(p_v);
            pd_v <= p_v;
        end
    always_ff @(posedge clk) if (p_v) pd_d <= p_d[pb*128 +: 128];

    // sums
    logic         s_v, sb;
    logic [127:0] s_d, s_low;
    npu_link_rx #(.W(1 + TOK_W + GD_W + 2 + 128), .LG(4)) u_so (.clk, .rst_n, .v(so_v), .d({so_last, so_token, so_index, so_d}), .credit(so_credit),
        .o_valid(s_v), .o_ready(!sb || o_ready), .o_data({o_last, o_token, o_index, s_d}));
    assign o_valid = s_v && sb;
    assign o_data  = {s_d, s_low};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                       sb <= 1'b0;
        else if (s_v && (!sb || o_ready)) sb <= !sb;
    always_ff @(posedge clk) if (s_v && !sb) s_low <= s_d;
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_pd: assert property (@(posedge clk) disable iff (!rst_n) pd_valid |-> room);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
