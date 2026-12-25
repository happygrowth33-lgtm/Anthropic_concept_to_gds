// ucie_logphy_syn: ucie_logphy with the forwarded clock tied to clk, only for synthesis.
//
// The flow scripts know one clock. rx_clk has the same frequency, and the only paths between the two are
// the Gray pointer, two status bits and settings that stand still while flits run, so timing both with
// one clock is not too kind: it checks these paths as well.
`default_nettype none
module ucie_logphy_syn
    import ucie_phy_pkg::*;
(
    input  wire              clk,
    input  wire              rst_n,
    input  wire              lp_irdy,
    input  wire              lp_valid,
    input  wire [FLIT_W-1:0] lp_data,
    output logic             pl_trdy,
    output logic             pl_valid,
    output logic [FLIT_W-1:0] pl_data,
    output logic             pl_error,
    input  wire [3:0]        lp_state_req,
    output logic [3:0]       pl_state_sts,
    output logic             pl_inband_pres,
    input  wire              lp_linkerror,
    output logic             pl_trainerror,
    output logic             pl_stallreq,
    input  wire              lp_stallack,
    output logic             pl_clk_req,
    input  wire              lp_clk_ack,
    input  wire              lp_wake_req,
    output logic             pl_wake_ack,
    input  wire [31:0]       lp_cfg,
    input  wire              lp_cfg_vld,
    output logic             pl_cfg_crd,
    output logic [31:0]      pl_cfg,
    output logic             pl_cfg_vld,
    input  wire              lp_cfg_crd,
    output logic [LANES-1:0][UI-1:0] tx_data,
    output logic [UI-1:0]    tx_vld,
    output logic [REDS-1:0][UI-1:0] tx_red,
    output logic             tx_en,
    input  wire [LANES-1:0][UI-1:0] rx_data,
    input  wire [UI-1:0]     rx_vld,
    input  wire [REDS-1:0][UI-1:0] rx_red,
    output logic             sb_tx_data,
    output logic             sb_tx_clk_en,
    input  wire              sb_rx_data,
    input  wire              sb_rx_clk_en,
    output logic             afe_req,
    output logic [1:0]       afe_step,
    input  wire              afe_ack,
    input  wire [AFE_W-1:0]  afe_ok,
    output logic [4:0]       o_ltsm,
    output logic [REDS-1:0][7:0] o_tx_map,
    output logic [7:0]       o_retrains,
    output logic [15:0]      o_frame_errs,
    output logic [15:0]      o_sb_errs
);
    ucie_logphy u_phy (.rx_clk(clk), .*);
endmodule
`default_nettype wire
