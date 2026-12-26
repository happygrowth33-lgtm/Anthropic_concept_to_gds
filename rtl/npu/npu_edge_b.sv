// npu_edge_b: what stands at the weight edge of tile B. Memories and wires, nothing is decided here.
//
//   words from flash, through npu_mid_core -> two registers -> down the strip to HBM, at the left
//   words from HBM, up the strip at the left -> register -> buffer -> tile B, at the right
//   results of tile B -> RAM -> npu_mid_core
// Beside the wide wires is room for the sums over the experts (eng_reduce), whose terms come from the HBM end as well.
// Everything else that passes gets a register, see npu_edge_a.
`default_nettype none
module npu_edge_b import eng_pkg::*; #(
    parameter int ROWS    = 32,
    parameter int XA_W    = 12,
    parameter int FIFO_LG = 9,                  // buffer behind HBM, words of 256 bytes
    parameter int BUF_LG  = 5,
    localparam int SG_W   = 2 + Q_W + 6 + 7 + XA_W + 7,     // see npu_edge_a
    localparam int HR_W   = 1 + HM_W,           // {valid, address}
    localparam int RQ_W   = 2 + PS_W + 128,     // {valid, write, address, beat}
    localparam int SO_W   = 2 + TOK_W + GD_W + 2 + 128,     // {valid, last, token, index, beat}
    localparam int DM_W   = 328
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [GD_W:0]       cfg_gd,
    // along the strip
    output logic                hw_v_o,
    output logic [2047:0]       hw_d,
    input  wire                 hd_v,
    input  wire  [2047:0]       hd_d,
    output logic [DM_W-1:0]     dm_o,           // {mark of a copy's word, answers for copies, hr, rq, so}: reads of the ring, store of the down results, sums
    input  wire  [2:0]          cr_i,           // places given back: {hw, hr, rq}
    input  wire                 so_credit,
    input  wire                 pd_v,
    input  wire  [127:0]        pd_d,
    input  wire  [2:0]          cu_k_i,         // not 0: pd_d is something for a copy instead, see npu_hbm_end
    output logic [3:0]          xw_v_o,
    output logic [3:0][4:0]     xw_row_o,
    output logic [3:0][XA_W-3:0] xw_addr_o,
    output logic [3:0][71:0]    xw_data_o,
    // tile B
    output logic                sg_valid_o,
    input  wire                 sg_ready_i,
    output logic [SG_W-1:0]     sg_o,
    output logic                w_valid,
    input  wire                 w_ready,
    output logic [2047:0]       w_data,
    input  wire                 y_valid,
    input  yr_t                 y_side,
    input  wire  [3:0][7:0][57:0] y_data,
    // what stands still, for the pins beside sg: the setting, constants, the reset passed on
    input  wire                 s32_i,
    output logic                cfg_s32,
    output logic [5:0]          seg_groups,     // 1
    output logic                x_gnt,          // 1: the activations beside the tile are its own
    output logic                t_rst_n,
    // npu_mid_core
    input  wire  [2047:0]       i_data,
    input  wire                 hw_load,
    input  wire                 hw_v_i,
    input  wire                 hw_c_i,         // it belongs to a copy
    output logic [2:0]          cu_k_o,
    output logic [127:0]        cu_d_o,
    input  wire  [7:0]          cs_i,
    output logic                wb_pop,         // tile B took a word a cycle ago
    output logic                hd_v_o,         // a word came from HBM a cycle ago
    input  wire                 sg_valid_i,
    output logic                sg_ready_o,
    input  wire  [SG_W-1:0]     sg_i,
    output logic                y_room,
    output logic                r_valid,
    input  wire                 r_ready,
    output yr_t                 r_side,
    output logic [3:0][7:0][57:0] r_data,
    input  wire  [HR_W-1:0]     hr_i,
    input  wire  [RQ_W-1:0]     rq_i,
    output logic [2:0]          cr_o,
    input  wire  [3:0]          xw_v_i,
    input  wire  [3:0][4:0]     xw_row_i,
    input  wire  [3:0][XA_W-3:0] xw_addr_i,
    input  wire  [3:0][71:0]    xw_data_i,
    input  wire                 rd_valid,       // terms of the sums, requests for them
    output logic                rd_ready,
    input  rd_t                 rd,
    output logic                pr_valid,
    input  wire                 pr_ready,
    output logic [PS_W-1:0]     pr_addr,
    output logic                ev_tile         // for the observer
);
    logic [HR_W-1:0] hr_o;
    logic [RQ_W-1:0] rq_o;
    logic [SO_W-1:0] so_o;
    logic            hw_c_o;
    logic [7:0]      cs_o;
    assign dm_o       = {hw_c_o, cs_o, (DM_W-9)'({hr_o, rq_o, so_o})};
    assign seg_groups = 6'd1;
    assign x_gnt      = 1'b1;
    assign t_rst_n    = rst_n;
    always_ff @(posedge clk) cfg_s32 <= s32_i;
    logic [2047:0] h_d;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            hr_o   <= '0;
            rq_o   <= '0;
            cr_o   <= '0;
            xw_v_o <= '0;
            wb_pop <= 1'b0;
            hd_v_o <= 1'b0;
            hw_v_o <= 1'b0;
            hw_c_o <= 1'b0;
            cs_o   <= '0;
            cu_k_o <= '0;
        end else begin
            hr_o   <= hr_i;
            rq_o   <= rq_i;
            cr_o   <= cr_i;
            xw_v_o <= xw_v_i;
            wb_pop <= ev_tile;
            hd_v_o <= hd_v;
            hw_v_o <= hw_v_i;
            hw_c_o <= hw_c_i;
            cs_o   <= cs_i;
            cu_k_o <= cu_k_i;
        end
    always_ff @(posedge clk) begin
        for (int b = 0; b < 4; b++) if (xw_v_i[b]) {xw_row_o[b], xw_addr_o[b], xw_data_o[b]} <= {xw_row_i[b], xw_addr_i[b], xw_data_i[b]};
        if (hw_load) h_d  <= i_data;            // waits here until the far end has a place
        if (hw_v_i)  hw_d <= h_d;
        if (cu_k_i != '0) cu_d_o <= pd_d;
    end

    // The output of the RAM is the word at the tile. Places are given away in weight_stage_ctl, with the request.
    // The register in front halves the way: the memories stand up to 400 um beside the wires that bring the words.
    logic [FIFO_LG-1:0] wa, ra;
    logic               re;
    logic [2047:0]      b_d;
    always_ff @(posedge clk) if (hd_v) b_d <= hd_d;
    npu_ramfifo #(.LG(FIFO_LG)) u_q (.clk, .rst_n, .put(hd_v_o), .waddr(wa), .re, .raddr(ra), .valid(w_valid), .ready(w_ready));
    ram_1r1w #(.AW(FIFO_LG), .DW(2048)) u_fifo (.clk, .we(hd_v_o), .waddr(wa), .wdata(b_d), .re, .raddr(ra), .rdata(w_data));
    assign ev_tile = w_valid && w_ready;

    eng_fifo #(.W(SG_W), .LG(1)) u_sg (.clk, .rst_n, .i_valid(sg_valid_i), .i_ready(sg_ready_o), .i_data(sg_i), .o_valid(sg_valid_o), .o_ready(sg_ready_i), .o_data(sg_o));
    npu_results #(.ROWS(ROWS)) u_res (.clk, .rst_n, .go(sg_valid_i && sg_ready_o), .tok(sg_i[6:0]), .y_room, .y_valid, .y_side, .y_data, .r_valid, .r_ready, .r_side, .r_data);

    // ------------------------------------------------------------- sums
    logic [BUF_LG-1:0] b_waddr, b_raddr;
    logic              b_re, pd_valid;
    logic [1:0]        pb;                      // a word of the store comes in four beats
    logic [511:0]      b_data;
    assign pd_valid = pd_v && pb == '1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) pb <= '0;
        else        pb <= pb + 2'(pd_v);
    for (genvar k = 0; k < 4; k++) begin : quarter
        ram_1r1w #(.AW(BUF_LG), .DW(128)) u_buf (.clk, .we(pd_v && pb == 2'(k)), .waddr(b_waddr), .wdata(pd_d), .re(b_re), .raddr(b_raddr), .rdata(b_data[k*128 +: 128]));
    end
    logic              o_valid, o_ready, o_last, so_rdy, ob, so_v;
    logic [TOK_W-1:0]  o_token;
    logic [GD_W+1:0]   o_index;
    logic [7:0][31:0]  o_data;
    logic [SO_W-2:0]   so_d;
`ifdef HARD_MACROS
    eng_reduce u_reduce (
`else
    eng_reduce #(.BUF_LG(BUF_LG)) u_reduce (
`endif
        .clk, .rst_n, .cfg_gd, .rd_valid, .rd_ready, .rd, .pr_valid, .pr_ready, .pr_addr, .pd_valid,
        .b_waddr, .b_re, .b_raddr, .b_data, .o_valid, .o_ready, .o_token, .o_index, .o_last, .o_data);
    assign o_ready = so_rdy && ob;              // a sum leaves in two beats
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                 ob <= 1'b0;
        else if (o_valid && so_rdy) ob <= !ob;
    npu_link_tx #(.W(SO_W-1), .LG(4)) u_so (.clk, .rst_n, .i_valid(o_valid), .i_ready(so_rdy), .i_data({o_last, o_token, o_index, ob ? o_data[7:4] : o_data[3:0]}),
        .v(so_v), .d(so_d), .credit(so_credit));
    assign so_o = {so_v, so_d};
endmodule
`default_nettype wire
