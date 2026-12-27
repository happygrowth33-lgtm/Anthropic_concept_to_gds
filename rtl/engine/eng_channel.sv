// eng_channel: what stands beside one HBF channel, in the shape it has on the die: the read lanes (npu_rd_core), the strip (npu_strip) and
// the end of its wires at the HBM port (npu_hbm_end). Same ports as the first version, which was made of m4_slice.
`default_nettype none
module eng_channel import eng_pkg::*; #(
    parameter int NCH     = 16,
    parameter int ROWS    = 32,
    parameter int BANK_LG = 5,                  // see m4_slice
    parameter int SLOT_LG = 6,
    parameter int XA_W    = 12,                 // activation RAM of a token row: 2**XA_W words in 4 banks
    parameter int PART_LG = 7,                  // 128 parts: a ring of half a layer holds 96 of them
    parameter int HA_W    = 20,
    parameter int FIFO_LG = 9,
    parameter int HAD_W   = HM_W,               // HBM address
    parameter int BUF_LG  = 5,                  // down results on their way back from the store
    localparam int CH_W   = $clog2(NCH)
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [CH_W-1:0]     ch_i,           // number of this strip, one more than that of the strip before it; the dispatcher gives 0
    output logic [CH_W-1:0]     ch_o,
    input  wire                 last_i,         // from the strip behind it: 0; 1 where the chain ends
    output logic                last_o,
    input  wire  [HA_W:0]       cfg_ring,
    input  wire                 cfg_s32,
    input  wire  [1:0][5:0]     cfg_grps,
    input  wire  [1:0][6:0]     cfg_units,
    input  wire  [1:0][5:0]     cfg_pad,
    input  wire  [1:0][15:0]    cfg_pages,
    input  wire  [1:0]          cfg_ahead,
    input  wire  signed [5:0]   cfg_exp_i, cfg_exp_o, cfg_exp_d,
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,
    // chain, side of the dispatcher
    input  wire  [3:0]          dn_v_i,
    input  wire  [3:0][ROW_W-1:0] dn_row_i,
    input  wire  [3:0][XB_W-1:0] dn_addr_i,
    input  wire  [3:0][71:0]    dn_data_i,
    input  wire                 cm_v_i,
    input  wire  [1:0]          cm_op_i,        // op_t; a macro has no types
    input  wire  [CM_W-1:0]     cm_d_i,
    output logic [3:0]          up_v_o,
    output logic [3:0][Q_W-1:0] up_q_o,
    output logic [3:0][ROW_W-1:0] up_row_o,
    output logic [3:0][XB_W-1:0] up_addr_o,
    output logic [3:0][71:0]    up_data_o,
    output logic [EV_W-1:0]     ev_o,
    input  wire                 gn_i,
    // chain, far side
    output logic [3:0]          dn_v_o,
    output logic [3:0][ROW_W-1:0] dn_row_o,
    output logic [3:0][XB_W-1:0] dn_addr_o,
    output logic [3:0][71:0]    dn_data_o,
    output logic                cm_v_o,
    output logic [1:0]          cm_op_o,
    output logic [CM_W-1:0]     cm_d_o,
    input  wire  [3:0]          up_v_i,
    input  wire  [3:0][Q_W-1:0] up_q_i,
    input  wire  [3:0][ROW_W-1:0] up_row_i,
    input  wire  [3:0][XB_W-1:0] up_addr_i,
    input  wire  [3:0][71:0]    up_data_i,
    input  wire  [EV_W-1:0]     ev_i,
    output logic                gn_o,
    // HBF, four AXI read ports
    output logic [3:0]          ar_valid,
    input  wire  [3:0]          ar_ready,
    output logic [3:0][13:0]    ar_id,
    output logic [3:0][35:0]    ar_addr,
    output logic [3:0][7:0]     ar_len,
    output logic [3:0][8:0]     ar_user,
    input  wire  [3:0]          r_valid,
    output logic [3:0]          r_ready,
    input  wire  [3:0][13:0]    r_id,
    input  wire  [3:0][511:0]   r_data,
    input  wire  [3:0][8:0]     r_user,
    // HBM: the weights that wait and those that stay
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [HAD_W-1:0]    hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [HAD_W-1:0]    hr_addr,
    input  wire                 hd_valid,
    input  wire  [2047:0]       hd_data,
    // store of the down results, 32 x BF16 per word; reads in order, a read after a write returns the new word
    output logic                pw_valid,
    input  wire                 pw_ready,
    output logic [PS_W-1:0]     pw_addr,
    output logic [511:0]        pw_data,
    output logic                pr_valid,
    input  wire                 pr_ready,
    output logic [PS_W-1:0]     pr_addr,
    input  wire                 pd_valid,
    input  wire  [511:0]        pd_data,
    // sums of this channel's outputs, FP32
    output logic                o_valid,
    input  wire                 o_ready,
    output logic [TOK_W-1:0]    o_token,
    output logic [GD_W+1:0]     o_index,
    output logic                o_last,
    output logic [7:0][31:0]    o_data,
    // for the observer
    output logic [3:0]          ev_fatal,
    output logic [3:0]          ev_refresh,
    output logic [1:0]          ev_tile
);
    localparam int CF_W = 2 + HA_W + 1 + 1 + 12 + 14 + 12 + 32 + 18 + NQ*XB_W;
    logic [CF_W-1:0] cfg_o;
    logic [3:0]           l_v, lb, ev_v;        // joint of npu_strip with the flash end
    logic [3:0][511:0]    l_d;
    logic [327:0]         dm;
    logic [3:0][26:0]     ev;                   // {lost, status, page}
    assign r_ready = '1;
    always_comb for (int p = 0; p < 4; p++) {ev_fatal[p], ev_refresh[p]} = {ev_v[p] && ev[p][26], ev_v[p] && !ev[p][26]};
    npu_rd_core #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG)) u_rd (.lc(dm[39:0]), .cu_k(dm[42:40]), .cu_d(dm[170:43]), .cs(), .wr_v(), .wr(), .wb_v('0), .wb('0), .wr_free('0), .*);
    npu_strip #(.NCH(NCH), .ROWS(ROWS), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .HAD_W(HAD_W), .FIFO_LG(FIFO_LG), .BUF_LG(BUF_LG)) u_strip (
        .cfg_i({cfg_ahead, cfg_ring, cfg_s32, cfg_grps, cfg_units, cfg_pad, cfg_pages, cfg_exp_i, cfg_exp_o, cfg_exp_d, cfg_qa}), .cfg_o,
        .ul_v_i(l_v), .ul_d_i(l_d), .um_i(136'(lb)), .dl_v_o(), .dl_d_o(), .dm_o(dm), .clk_f(), .rst_f_n(),
        .fw_valid(), .fw_ready(1'b1), .cu_k('0), .cu_d('0), .cu_ready(), .cs(), .*);        // no copies here, see rtl/soc/chan_port.sv
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_live: assert property (@(posedge clk) disable iff (!rst_n) ev_fatal == '0);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
