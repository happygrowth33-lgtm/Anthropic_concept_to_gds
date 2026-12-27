// npu_channel: the whole strip of a channel as it is laid out, from the PHY of the die-to-die link to the HBM edge: npu_flash_end and npu_strip.
// The reset comes from the die and may take some cycles from one end to the other: after it the first word on a chain or an order waits 16 cycles.
`default_nettype none
module npu_channel import eng_pkg::*; #(
    localparam int CF_W = 2 + 21 + 1 + 12 + 14 + 12 + 32 + 18 + NQ*XB_W     // see npu_strip
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [3:0]          ch_i,           // number of this strip, one more than that of the strip before it; the dispatcher gives 0
    output logic [3:0]          ch_o,
    input  wire                 last_i,         // from the strip behind it: 0; 1 where the chain ends
    output logic                last_o,
    input  wire  [CF_W-1:0]     cfg_i,
    output logic [CF_W-1:0]     cfg_o,
    // PHY (RDI)
    output logic                r_lp_valid, r_lp_irdy,
    output logic [2047:0]       r_lp_data,
    input  wire                 r_pl_trdy, r_pl_valid,
    input  wire  [2047:0]       r_pl_data,
    input  wire                 r_pl_error,
    output logic [3:0]          r_lp_state_req,
    input  wire  [3:0]          r_pl_state_sts,
    input  wire                 r_pl_stallreq,
    output logic                r_lp_stallack,
    input  wire                 r_pl_inband_pres, r_pl_clk_req,
    output logic                r_lp_clk_ack, r_lp_wake_req,
    input  wire                 r_pl_wake_ack,
    output logic                r_lp_linkerror,
    input  wire                 r_pl_trainerror,
    output logic [31:0]         r_lp_cfg,
    output logic                r_lp_cfg_vld,
    input  wire                 r_pl_cfg_crd,
    input  wire  [31:0]         r_pl_cfg,
    input  wire                 r_pl_cfg_vld,
    output logic                r_lp_cfg_crd,
    output logic                phy_rst_n,
    // chain of the link's registers
    input  wire                 cs_v_i,
    input  wire  [52:0]         cs_i,
    output logic                ca_v_o,
    output logic [31:0]         ca_o,
    output logic                irq_o,
    output logic                cs_v_o,
    output logic [52:0]         cs_o,
    input  wire                 ca_v_i,
    input  wire  [31:0]         ca_i,
    input  wire                 irq_i,
    // chain of the engine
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
    input  wire                 gn_i,           // a part has come from flash in all channels; the first strip makes the event itself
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
    // HBM and store, see npu_hbm_end
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [HM_W-1:0]     hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [HM_W-1:0]     hr_addr,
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
    output logic [7:0][31:0]    o_data,
    // copies between flash and HBM, see chan_port
    output logic                fw_valid,       // the word stands at hw_data
    input  wire                 fw_ready,
    input  wire  [2:0]          cu_k,
    input  wire  [127:0]        cu_d,
    output logic                cu_ready,
    output logic [7:0]          cs,
    output logic [1:0]          ev_tile
);
    logic [3:0]        l_v;
    logic [3:0][511:0] l_d;
    logic [135:0]      um;
    logic [327:0]      dm;
    logic              clk_f, rst_f_n;
    npu_flash_end u_flash (.clk(clk_f), .rst_n(rst_f_n), .lc(dm[39:0]), .cu_k(dm[42:40]), .cu_d(dm[170:43]), .*);
    npu_strip     u_strip (.ul_v_i(l_v), .ul_d_i(l_d), .um_i(um), .dl_v_o(), .dl_d_o(), .dm_o(dm), .*);
endmodule
`default_nettype wire
