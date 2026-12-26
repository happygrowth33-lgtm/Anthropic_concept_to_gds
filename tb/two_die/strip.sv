// eng_channel as the two-die bench needs it: the strip of a channel with its real flash end, so npu_channel, under the name and with the ports that
// expert_engine knows. rtl/engine/eng_channel.sv ends at four AXI ports; here npu_flash_end goes on from there to the PHY. Only wires.
//
// expert_engine has no ports for what lies beyond the AXI ports: the interface to the PHY and the chain of the link's registers. The bench drives and
// reads them by name (r_*, cs_*, ca_*, irq_*). The AXI ports of the engine are dead.
// Without REAL_CHANNEL the parts of npu_channel stand here, so that they can be small; with it npu_channel itself, in the size of the product.
//
// The write wires of the read lanes are tied to 0 inside npu_rd_core. The bench has to load the flash through them, so it takes them over by force, at
// the bottom end of the lane, where a strip that can write would drive them.
`default_nettype none
module eng_channel import eng_pkg::*; #(
    parameter int NCH     = 16,
    parameter int ROWS    = 32,
    parameter int BANK_LG = 5,
    parameter int SLOT_LG = 6,
    parameter int XA_W    = 12,
    parameter int PART_LG = 7,
    parameter int HA_W    = 20,
    parameter int FIFO_LG = 9,
    parameter int HAD_W   = HM_W,
    parameter int BUF_LG  = 5,
    localparam int CH_W   = $clog2(NCH)
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [CH_W-1:0]     ch_i,
    output logic [CH_W-1:0]     ch_o,
    input  wire                 last_i,
    output logic                last_o,
    input  wire  [HA_W:0]       cfg_ring,
    input  wire                 cfg_s32,
    input  wire  [1:0][5:0]     cfg_grps,
    input  wire  [1:0][6:0]     cfg_units,
    input  wire  [1:0][5:0]     cfg_pad,
    input  wire  [1:0][15:0]    cfg_pages,
    input  wire  signed [5:0]   cfg_exp_i, cfg_exp_o, cfg_exp_d,
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,
    input  wire  [3:0]          dn_v_i,
    input  wire  [3:0][ROW_W-1:0] dn_row_i,
    input  wire  [3:0][XB_W-1:0] dn_addr_i,
    input  wire  [3:0][71:0]    dn_data_i,
    input  wire                 cm_v_i,
    input  wire  [1:0]          cm_op_i,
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
    output logic [1:0]          cm_op_o,
    output logic [CM_W-1:0]     cm_d_o,
    input  wire  [3:0]          up_v_i,
    input  wire  [3:0][Q_W-1:0] up_q_i,
    input  wire  [3:0][ROW_W-1:0] up_row_i,
    input  wire  [3:0][XB_W-1:0] up_addr_i,
    input  wire  [3:0][71:0]    up_data_i,
    input  wire  [EV_W-1:0]     ev_i,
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
    output logic [7:0][31:0]    o_data,
    output logic [3:0]          ev_fatal,
    output logic [3:0]          ev_refresh,
    output logic [1:0]          ev_tile
);
    // ---- the other way out of the strip: PHY and register chain, driven and read by the bench
    logic          r_lp_valid, r_lp_irdy, r_pl_trdy, r_pl_valid, r_pl_error, r_pl_stallreq, r_lp_stallack, r_pl_inband_pres, r_pl_clk_req, r_lp_clk_ack,
                   r_lp_wake_req, r_pl_wake_ack, r_lp_linkerror, r_pl_trainerror, r_lp_cfg_vld, r_pl_cfg_crd, r_pl_cfg_vld, r_lp_cfg_crd, phy_rst_n;
    logic [2047:0] r_lp_data, r_pl_data;
    logic [3:0]    r_lp_state_req, r_pl_state_sts;
    logic [31:0]   r_lp_cfg, r_pl_cfg;
    logic          cs_v_i, ca_v_o, irq_o, cs_v_o, ca_v_i, irq_i;
    logic [52:0]   cs_i, cs_o;
    logic [31:0]   ca_o, ca_i;
    // ---- writes: into the lanes at their bottom end, and what comes back there
    logic [3:0]        wr_v_i, b_v_o;
    logic [3:0][128:0] wr_i;
    logic [3:0][25:0]  b_o;
    logic [3:0][1:0]   wr_free_o;
    // ---- joint of flash end and strip, for the observers
    logic [3:0]        l_v;
    logic [3:0][511:0] l_d;
    logic [39:0]       lc;
    logic [3:0]        ev_v;
    logic [3:0][26:0]  ev;
    localparam int CF_W = HA_W + 1 + 1 + 12 + 14 + 12 + 32 + 18 + NQ*XB_W;
    logic [CF_W-1:0]   cfg_i, cfg_o;
    assign cfg_i = {cfg_ring, cfg_s32, cfg_grps, cfg_units, cfg_pad, cfg_pages, cfg_exp_i, cfg_exp_o, cfg_exp_d, cfg_qa};
    assign {ar_valid, ar_id, ar_addr, ar_len, ar_user} = '0;
    assign r_ready = '1;
    always_comb for (int p = 0; p < 4; p++) {ev_fatal[p], ev_refresh[p]} = {ev_v[p] && ev[p][26], ev_v[p] && !ev[p][26]};
`ifdef REAL_CHANNEL
    npu_channel u_chan (.*);
    assign l_v  = u_chan.l_v;
    assign l_d  = u_chan.l_d;
    assign lc   = u_chan.dm[39:0];
    assign ev_v = u_chan.u_flash.ev_v;
    assign ev   = u_chan.u_flash.ev;
    for (genvar p = 0; p < 4; p++) begin : door
        always_comb begin
            force u_chan.u_flash.u_rd.lane[p].u_lane.wr_v_i = wr_v_i[p];
            force u_chan.u_flash.u_rd.lane[p].u_lane.wr_i   = wr_i[p];
        end
        assign b_v_o[p]     = u_chan.u_flash.u_rd.lane[p].u_lane.b_v_o;
        assign b_o[p]       = u_chan.u_flash.u_rd.lane[p].u_lane.b_o;
        assign wr_free_o[p] = u_chan.u_flash.u_rd.lane[p].u_lane.wr_free_o;
    end
`else
    logic [135:0]      um;
    logic [327:0]      dm;
    logic              clk_f, rst_f_n;
    // times of the sideband shortened as in all benches, sizes of the strip small; everything else as in npu_channel
    npu_flash_end #(.SB_REPEAT(4_000), .SB_HOLD(16_000), .SB_LIMIT(32_000), .REG_LIMIT(12_000)) u_flash (.clk(clk_f), .rst_n(rst_f_n), .lc(dm[39:0]), .*);
    npu_strip #(.NCH(NCH), .ROWS(ROWS), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .HAD_W(HAD_W), .FIFO_LG(FIFO_LG), .BUF_LG(BUF_LG)) u_strip (
        .ul_v_i(l_v), .ul_d_i(l_d), .um_i(um), .dl_v_o(), .dl_d_o(), .dm_o(dm), .*);
    assign lc   = dm[39:0];
    assign ev_v = u_flash.ev_v;
    assign ev   = u_flash.ev;
    for (genvar p = 0; p < 4; p++) begin : door
        always_comb begin
            force u_flash.u_rd.lane[p].u_lane.wr_v_i = wr_v_i[p];
            force u_flash.u_rd.lane[p].u_lane.wr_i   = wr_i[p];
        end
        assign b_v_o[p]     = u_flash.u_rd.lane[p].u_lane.b_v_o;
        assign b_o[p]       = u_flash.u_rd.lane[p].u_lane.b_o;
        assign wr_free_o[p] = u_flash.u_rd.lane[p].u_lane.wr_free_o;
    end
`endif
endmodule
`default_nettype wire
