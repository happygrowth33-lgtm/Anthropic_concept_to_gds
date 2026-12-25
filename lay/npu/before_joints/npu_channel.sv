// npu_channel: the whole strip of a channel as it is laid out, from the PHY of the die-to-die link to the HBM edge: npu_flash_end and npu_strip.
// The reset comes from the die and may take some cycles from one end to the other: after it the first word on a chain or an order waits 16 cycles.
`default_nettype none
module npu_channel import eng_pkg::*; #(
    localparam int CF_W = 21 + 1 + 12 + 14 + 12 + 32 + 18 + NQ*XB_W         // see npu_strip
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
    input  op_t                 cm_op_i,
    input  wire  [CM_W-1:0]     cm_d_i,
    output logic [3:0]          up_v_o,
    output logic [3:0][Q_W-1:0] up_q_o,
    output logic [3:0][ROW_W-1:0] up_row_o,
    output logic [3:0][XB_W-1:0] up_addr_o,
    output logic [3:0][71:0]    up_data_o,
    output logic [EV_W-1:0]     ev_o,
    output logic [3:0]          dn_v_o,
    output logic [3:0][ROW_W-1:0] dn_row_o,
    output logic [3:0][XB_W-1:0] dn_addr_o,
    output logic [3:0][71:0]    dn_data_o,
    output logic                cm_v_o,
    output op_t                 cm_op_o,
    output logic [CM_W-1:0]     cm_d_o,
    input  wire  [3:0]          up_v_i,
    input  wire  [3:0][Q_W-1:0] up_q_i,
    input  wire  [3:0][ROW_W-1:0] up_row_i,
    input  wire  [3:0][XB_W-1:0] up_addr_i,
    input  wire  [3:0][71:0]    up_data_i,
    input  wire  [EV_W-1:0]     ev_i,
    // HBM edge
    output logic                hw_v,
    output logic [2047:0]       hw_d,
    input  wire                 hw_credit,
    output logic                hr_v,
    output logic [HM_W-1:0]     hr_a,
    input  wire                 hr_credit,
    input  wire                 hd_v,
    input  wire  [2047:0]       hd_d,
    output logic                rq_v,
    output logic                rq_wr,
    output logic [PS_W-1:0]     rq_a,
    output logic [127:0]        rq_d,
    input  wire                 rq_credit,
    input  wire                 pd_v,
    input  wire  [127:0]        pd_d,
    output logic                so_v,
    output logic                so_last,
    output logic [TOK_W-1:0]    so_token,
    output logic [GD_W+1:0]     so_index,
    output logic [127:0]        so_d,
    input  wire                 so_credit,
    output logic [1:0]          ev_tile
);
    logic [3:0]        l_v;
    logic [3:0][511:0] l_d;
    logic [3:0]        lb;
    logic [39:0]       lc;
    npu_flash_end u_flash (.*);
    npu_strip     u_strip (.*);
endmodule
`default_nettype wire
