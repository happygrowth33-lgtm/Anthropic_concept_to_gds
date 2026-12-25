// hbf_link_core: one end of the HBF link, AXI over UCIe (AoU) for up to four ports.
//
// Wraps the open link core in third_party/tt-oca-harness-aou, which is used as it
// is. That core implements the Basic Profile of AoU: 10-bit IDs, 2-bit responses
// and 16 free bits (FLEX) in every message. HBF asks for 14-bit IDs, 3-bit
// responses and 9 user bits (tables 10 and 11), so the rest travels in FLEX:
//   AR, AW   FLEX = {3'b0, id[13:10], user[8:0]}
//   R, B     FLEX = {2'b0, resp[2], id[13:10], user[8:0]}
// Both ends must do so: this module, or hbf_link_dev at the base die. A die that
// implements the HBF profile (AoU appendix D: sync message, SYNC field, error
// message) will not understand it; hbf_link_cfg notices and keeps the link shut.
//
// Every request is one 64-byte beat or a burst of them; strobes are always set.
// The FDI is 256 bytes wide: one flit per cycle, 256 GB/s at 1 GHz.
`default_nettype none
module hbf_link_core #(
    parameter int PORTS   = 4,                  // AXI ports, one AoU resource plane each
    parameter int RX_AR   = 44,                 // receive buffers per port, in messages
    parameter int RX_AW   = 44,
    parameter int RX_B    = 44,
    parameter int RX_R    = 960,                // and in 5-byte granules, 14 per 64-byte beat
    parameter int RX_W    = 960,
    parameter int RD_MO   = 64,                 // read and write bursts in service at the
    parameter int WR_MO   = 32,                 // m_ ports, per port
    parameter int CREDIT_GAP = 0                // see hbf_link_cfg
) (
    input  wire                      clk,
    input  wire                      rst_n,

    // requests in, responses out: used at the NPU
    input  wire  [PORTS-1:0]         s_ar_valid,
    output logic [PORTS-1:0]         s_ar_ready,
    input  wire  [PORTS-1:0][13:0]   s_ar_id,
    input  wire  [PORTS-1:0][35:0]   s_ar_addr,
    input  wire  [PORTS-1:0][7:0]    s_ar_len,
    input  wire  [PORTS-1:0][8:0]    s_ar_user,
    output logic [PORTS-1:0]         s_r_valid,
    input  wire  [PORTS-1:0]         s_r_ready,
    output logic [PORTS-1:0][13:0]   s_r_id,
    output logic [PORTS-1:0][511:0]  s_r_data,
    output logic [PORTS-1:0][2:0]    s_r_resp,
    output logic [PORTS-1:0]         s_r_last,
    output logic [PORTS-1:0][8:0]    s_r_user,
    input  wire  [PORTS-1:0]         s_aw_valid,
    output logic [PORTS-1:0]         s_aw_ready,
    input  wire  [PORTS-1:0][13:0]   s_aw_id,
    input  wire  [PORTS-1:0][35:0]   s_aw_addr,
    input  wire  [PORTS-1:0][7:0]    s_aw_len,
    input  wire  [PORTS-1:0][8:0]    s_aw_user,
    input  wire  [PORTS-1:0]         s_w_valid,
    output logic [PORTS-1:0]         s_w_ready,
    input  wire  [PORTS-1:0][511:0]  s_w_data,
    input  wire  [PORTS-1:0]         s_w_last,
    output logic [PORTS-1:0]         s_b_valid,
    input  wire  [PORTS-1:0]         s_b_ready,
    output logic [PORTS-1:0][13:0]   s_b_id,
    output logic [PORTS-1:0][2:0]    s_b_resp,
    output logic [PORTS-1:0][8:0]    s_b_user,

    // requests out, responses in: used at the base die
    output logic [PORTS-1:0]         m_ar_valid,
    input  wire  [PORTS-1:0]         m_ar_ready,
    output logic [PORTS-1:0][13:0]   m_ar_id,
    output logic [PORTS-1:0][35:0]   m_ar_addr,
    output logic [PORTS-1:0][7:0]    m_ar_len,
    output logic [PORTS-1:0][8:0]    m_ar_user,
    input  wire  [PORTS-1:0]         m_r_valid,
    output logic [PORTS-1:0]         m_r_ready,
    input  wire  [PORTS-1:0][13:0]   m_r_id,
    input  wire  [PORTS-1:0][511:0]  m_r_data,
    input  wire  [PORTS-1:0][2:0]    m_r_resp,
    input  wire  [PORTS-1:0]         m_r_last,
    input  wire  [PORTS-1:0][8:0]    m_r_user,
    output logic [PORTS-1:0]         m_aw_valid,
    input  wire  [PORTS-1:0]         m_aw_ready,
    output logic [PORTS-1:0][13:0]   m_aw_id,
    output logic [PORTS-1:0][35:0]   m_aw_addr,
    output logic [PORTS-1:0][7:0]    m_aw_len,
    output logic [PORTS-1:0][8:0]    m_aw_user,
    output logic [PORTS-1:0]         m_w_valid,
    input  wire  [PORTS-1:0]         m_w_ready,
    output logic [PORTS-1:0][511:0]  m_w_data,
    output logic [PORTS-1:0]         m_w_last,
    input  wire  [PORTS-1:0]         m_b_valid,
    output logic [PORTS-1:0]         m_b_ready,
    input  wire  [PORTS-1:0][13:0]   m_b_id,
    input  wire  [PORTS-1:0][2:0]    m_b_resp,
    input  wire  [PORTS-1:0][8:0]    m_b_user,

    // UCIe flit-aware die-to-die interface, streaming protocol, flit format 6
    input  wire                      pl_valid,
    input  wire  [2047:0]            pl_data,
    input  wire                      pl_flit_cancel,
    input  wire                      pl_trdy,
    input  wire                      pl_stallreq,
    input  wire  [3:0]               pl_state_sts,
    input  wire                      pl_inband_pres,
    input  wire                      pl_clk_req,
    input  wire                      pl_wake_ack,
    input  wire                      pl_rx_active_req,
    output logic                     lp_valid,
    output logic                     lp_irdy,
    output logic [2047:0]            lp_data,
    output logic                     lp_stallack,
    output logic [3:0]               lp_state_req,
    output logic                     lp_wake_req,
    output logic                     lp_clk_ack,
    output logic                     lp_rx_active_sts,
    output logic                     lp_linkerror,

    // status and registers
    output logic                     link_ready,     // both dies are activated
    output logic                     link_down,      // lost while in use; needs a reset of both ends
    output logic                     link_error,     // the core reports an error in one of its registers, or the other
                                                     // die speaks another profile (see hbf_link_cfg)
    input  wire                      csr_valid,
    output logic                     csr_ready,
    input  wire                      csr_write,
    input  wire  [15:0]              csr_addr,
    input  wire  [31:0]              csr_wdata,
    output logic [31:0]              csr_rdata
);
    localparam int   AOU_ID     = 10;           // widths of the open core
    localparam int   AOU_ADDR   = 64;
    localparam int   FLEX       = 16;
    localparam int   USER       = 9;            // FLEX: user bits, then the upper ID bits,
    localparam int   HI         = 14 - AOU_ID;  // then the upper response bit
    localparam logic [2:0] SIZE = 3'd6;         // 64 bytes per beat
    localparam logic [1:0] INCR = 2'b01;

    logic        psel, penable, pwrite, pready, wake;
    logic [15:0] paddr;
    logic [31:0] pwdata, prdata;
    logic        e_reset, e_sid, e_mid, e_early, e_wdt, e_profile;

    hbf_link_cfg #(.PORTS(PORTS), .CREDIT_GAP(CREDIT_GAP)) u_cfg (
        .clk, .rst_n, .psel, .penable, .pwrite, .paddr, .pwdata, .pready, .prdata,
        .wake, .pl_state_sts, .ready(link_ready), .down(link_down), .mismatch(e_profile),
        .csr_valid, .csr_ready, .csr_write, .csr_addr, .csr_wdata, .csr_rdata);

    logic [PORTS-1:0][AOU_ID-1:0]   s_arid, s_awid, s_rid, s_bid, m_arid, m_awid, m_rid, m_bid;
    logic [PORTS-1:0][AOU_ADDR-1:0] s_araddr, s_awaddr, m_araddr, m_awaddr;
    logic [PORTS-1:0][FLEX-1:0]     s_arflex, s_awflex, s_rflex, s_bflex, m_arflex, m_awflex, m_rflex, m_bflex;
    logic [PORTS-1:0][1:0]          s_rresp, s_bresp, m_rresp, m_bresp;
    logic [PORTS-1:0][2:0]          size;
    logic [PORTS-1:0][1:0]          burst;

    always_comb
        for (int p = 0; p < PORTS; p++) begin
            size[p]     = SIZE;
            burst[p]    = INCR;
            // requests, NPU side
            s_arid[p]   = s_ar_id[p][AOU_ID-1:0];
            s_awid[p]   = s_aw_id[p][AOU_ID-1:0];
            s_araddr[p] = AOU_ADDR'(s_ar_addr[p]);
            s_awaddr[p] = AOU_ADDR'(s_aw_addr[p]);
            s_arflex[p] = FLEX'({s_ar_id[p][13:AOU_ID], s_ar_user[p]});
            s_awflex[p] = FLEX'({s_aw_id[p][13:AOU_ID], s_aw_user[p]});
            // responses, NPU side
            s_r_id[p]   = {s_rflex[p][USER +: HI], s_rid[p]};
            s_b_id[p]   = {s_bflex[p][USER +: HI], s_bid[p]};
            s_r_resp[p] = {s_rflex[p][USER + HI], s_rresp[p]};
            s_b_resp[p] = {s_bflex[p][USER + HI], s_bresp[p]};
            s_r_user[p] = s_rflex[p][USER-1:0];
            s_b_user[p] = s_bflex[p][USER-1:0];
            // requests, base-die side
            m_ar_id[p]   = {m_arflex[p][USER +: HI], m_arid[p]};
            m_aw_id[p]   = {m_awflex[p][USER +: HI], m_awid[p]};
            m_ar_addr[p] = m_araddr[p][35:0];
            m_aw_addr[p] = m_awaddr[p][35:0];
            m_ar_user[p] = m_arflex[p][USER-1:0];
            m_aw_user[p] = m_awflex[p][USER-1:0];
            // responses, base-die side
            m_rid[p]    = m_r_id[p][AOU_ID-1:0];
            m_bid[p]    = m_b_id[p][AOU_ID-1:0];
            m_rresp[p]  = m_r_resp[p][1:0];
            m_bresp[p]  = m_b_resp[p][1:0];
            m_rflex[p]  = FLEX'({m_r_resp[p][2], m_r_id[p][13:AOU_ID], m_r_user[p]});
            m_bflex[p]  = FLEX'({m_b_resp[p][2], m_b_id[p][13:AOU_ID], m_b_user[p]});
        end

    // Not before both dies have agreed: the far side sets its burst limits first.
    logic [PORTS-1:0] ar_go, aw_go, w_go, arready, awready, wready;
    assign ar_go      = s_ar_valid & {PORTS{link_ready}};
    assign aw_go      = s_aw_valid & {PORTS{link_ready}};
    assign w_go       = s_w_valid  & {PORTS{link_ready}};
    assign s_ar_ready = arready & {PORTS{link_ready}};
    assign s_aw_ready = awready & {PORTS{link_ready}};
    assign s_w_ready  = wready  & {PORTS{link_ready}};

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) link_error <= 1'b0;
        else        link_error <= e_reset || e_sid || e_mid || e_early || e_wdt || e_profile || lp_linkerror;

    AOU_TOP #(
        .RP_COUNT(PORTS), .FDI_CONFIG(packet_def_pkg::FDI_CFG_SP_256B),
        .RP0_RX_AW_FIFO_DEPTH(RX_AW), .RP0_RX_AR_FIFO_DEPTH(RX_AR), .RP0_RX_W_FIFO_DEPTH(RX_W),
        .RP0_RX_R_FIFO_DEPTH(RX_R),   .RP0_RX_B_FIFO_DEPTH(RX_B),
        .RP1_RX_AW_FIFO_DEPTH(RX_AW), .RP1_RX_AR_FIFO_DEPTH(RX_AR), .RP1_RX_W_FIFO_DEPTH(RX_W),
        .RP1_RX_R_FIFO_DEPTH(RX_R),   .RP1_RX_B_FIFO_DEPTH(RX_B),
        .RP2_RX_AW_FIFO_DEPTH(RX_AW), .RP2_RX_AR_FIFO_DEPTH(RX_AR), .RP2_RX_W_FIFO_DEPTH(RX_W),
        .RP2_RX_R_FIFO_DEPTH(RX_R),   .RP2_RX_B_FIFO_DEPTH(RX_B),
        .RP3_RX_AW_FIFO_DEPTH(RX_AW), .RP3_RX_AR_FIFO_DEPTH(RX_AR), .RP3_RX_W_FIFO_DEPTH(RX_W),
        .RP3_RX_R_FIFO_DEPTH(RX_R),   .RP3_RX_B_FIFO_DEPTH(RX_B),
        .RP0_M_RD_MO_CNT(RD_MO), .RP1_M_RD_MO_CNT(RD_MO), .RP2_M_RD_MO_CNT(RD_MO), .RP3_M_RD_MO_CNT(RD_MO),
        .RP0_M_WR_MO_CNT(WR_MO), .RP1_M_WR_MO_CNT(WR_MO), .RP2_M_WR_MO_CNT(WR_MO), .RP3_M_WR_MO_CNT(WR_MO),
        .TX_NXT_PACKING_EN(1)                   // flit data comes from a register
    ) u_aou (
        .I_CLK(clk), .I_RESETN(rst_n), .I_PCLK(clk), .I_PRESETN(rst_n),
        .I_AOU_APB_SI0_PSEL(psel), .I_AOU_APB_SI0_PENABLE(penable), .I_AOU_APB_SI0_PWRITE(pwrite),
        .I_AOU_APB_SI0_PADDR(32'(paddr)), .I_AOU_APB_SI0_PWDATA(pwdata),
        .O_AOU_APB_SI0_PRDATA(prdata), .O_AOU_APB_SI0_PREADY(pready), .O_AOU_APB_SI0_PSLVERR(),

        // base-die side: requests that arrived, their responses
        .O_AOU_RX_AXI_M_ARVALID(m_ar_valid), .I_AOU_RX_AXI_M_ARREADY(m_ar_ready),
        .O_AOU_RX_AXI_M_ARID(m_arid), .O_AOU_RX_AXI_M_ARADDR(m_araddr), .O_AOU_RX_AXI_M_ARLEN(m_ar_len),
        .O_AOU_RX_AXI_M_ARUSER(m_arflex), .O_AOU_RX_AXI_M_ARSIZE(), .O_AOU_RX_AXI_M_ARBURST(),
        .O_AOU_RX_AXI_M_ARLOCK(), .O_AOU_RX_AXI_M_ARCACHE(), .O_AOU_RX_AXI_M_ARPROT(), .O_AOU_RX_AXI_M_ARQOS(),
        .I_AOU_TX_AXI_M_RVALID(m_r_valid), .O_AOU_TX_AXI_M_RREADY(m_r_ready),
        .I_AOU_TX_AXI_M_RID(m_rid), .I_AOU_TX_AXI_M_RDATA(m_r_data), .I_AOU_TX_AXI_M_RRESP(m_rresp),
        .I_AOU_TX_AXI_M_RUSER(m_rflex), .I_AOU_TX_AXI_M_RLAST(m_r_last),
        .O_AOU_RX_AXI_M_AWVALID(m_aw_valid), .I_AOU_RX_AXI_M_AWREADY(m_aw_ready),
        .O_AOU_RX_AXI_M_AWID(m_awid), .O_AOU_RX_AXI_M_AWADDR(m_awaddr), .O_AOU_RX_AXI_M_AWLEN(m_aw_len),
        .O_AOU_RX_AXI_M_AWUSER(m_awflex), .O_AOU_RX_AXI_M_AWSIZE(), .O_AOU_RX_AXI_M_AWBURST(),
        .O_AOU_RX_AXI_M_AWLOCK(), .O_AOU_RX_AXI_M_AWCACHE(), .O_AOU_RX_AXI_M_AWPROT(), .O_AOU_RX_AXI_M_AWQOS(),
        .O_AOU_RX_AXI_M_WVALID(m_w_valid), .I_AOU_RX_AXI_M_WREADY(m_w_ready),
        .O_AOU_RX_AXI_M_WDATA(m_w_data), .O_AOU_RX_AXI_M_WLAST(m_w_last), .O_AOU_RX_AXI_M_WSTRB(), .O_AOU_RX_AXI_M_WUSER(),
        .I_AOU_TX_AXI_M_BVALID(m_b_valid), .O_AOU_TX_AXI_M_BREADY(m_b_ready),
        .I_AOU_TX_AXI_M_BID(m_bid), .I_AOU_TX_AXI_M_BRESP(m_bresp), .I_AOU_TX_AXI_M_BUSER(m_bflex),

        // NPU side: requests to send, the responses that came back
        .I_AOU_TX_AXI_S_ARVALID(ar_go), .O_AOU_TX_AXI_S_ARREADY(arready),
        .I_AOU_TX_AXI_S_ARID(s_arid), .I_AOU_TX_AXI_S_ARADDR(s_araddr), .I_AOU_TX_AXI_S_ARLEN(s_ar_len),
        .I_AOU_TX_AXI_S_ARSIZE(size), .I_AOU_TX_AXI_S_ARBURST(burst), .I_AOU_TX_AXI_S_ARUSER(s_arflex),
        .I_AOU_TX_AXI_S_ARLOCK('0), .I_AOU_TX_AXI_S_ARCACHE('0), .I_AOU_TX_AXI_S_ARPROT('0), .I_AOU_TX_AXI_S_ARQOS('0),
        .O_AOU_RX_AXI_S_RVALID(s_r_valid), .I_AOU_RX_AXI_S_RREADY(s_r_ready),
        .O_AOU_RX_AXI_S_RID(s_rid), .O_AOU_RX_AXI_S_RDATA(s_r_data), .O_AOU_RX_AXI_S_RRESP(s_rresp),
        .O_AOU_RX_AXI_S_RUSER(s_rflex), .O_AOU_RX_AXI_S_RLAST(s_r_last),
        .I_AOU_TX_AXI_S_AWVALID(aw_go), .O_AOU_TX_AXI_S_AWREADY(awready),
        .I_AOU_TX_AXI_S_AWID(s_awid), .I_AOU_TX_AXI_S_AWADDR(s_awaddr), .I_AOU_TX_AXI_S_AWLEN(s_aw_len),
        .I_AOU_TX_AXI_S_AWSIZE(size), .I_AOU_TX_AXI_S_AWBURST(burst), .I_AOU_TX_AXI_S_AWUSER(s_awflex),
        .I_AOU_TX_AXI_S_AWLOCK('0), .I_AOU_TX_AXI_S_AWCACHE('0), .I_AOU_TX_AXI_S_AWPROT('0), .I_AOU_TX_AXI_S_AWQOS('0),
        .I_AOU_TX_AXI_S_WVALID(w_go), .O_AOU_TX_AXI_S_WREADY(wready),
        .I_AOU_TX_AXI_S_WDATA(s_w_data), .I_AOU_TX_AXI_S_WLAST(s_w_last), .I_AOU_TX_AXI_S_WSTRB('1), .I_AOU_TX_AXI_S_WUSER('0),
        .O_AOU_RX_AXI_S_BVALID(s_b_valid), .I_AOU_RX_AXI_S_BREADY(s_b_ready),
        .O_AOU_RX_AXI_S_BID(s_bid), .O_AOU_RX_AXI_S_BRESP(s_bresp), .O_AOU_RX_AXI_S_BUSER(s_bflex),

        // die-to-die interface
        .I_FDI_PL_0_VALID(pl_valid), .I_FDI_PL_0_DATA(pl_data), .I_FDI_PL_0_FLIT_CANCEL(pl_flit_cancel),
        .I_FDI_PL_0_TRDY(pl_trdy), .I_FDI_PL_0_STALLREQ(pl_stallreq), .I_FDI_PL_0_STATE_STS(pl_state_sts),
        .O_FDI_LP_0_DATA(lp_data), .O_FDI_LP_0_VALID(lp_valid), .O_FDI_LP_0_IRDY(lp_irdy), .O_FDI_LP_0_STALLACK(lp_stallack),
        .I_PL_INBAND_PRES(pl_inband_pres), .I_PL_CLK_REQ(pl_clk_req), .I_PL_WAKE_ACK(pl_wake_ack),
        .I_PL_RX_ACTIVE_REQ(pl_rx_active_req),
        .O_LP_STATE_REQ(lp_state_req), .O_LP_WAKE_REQ(lp_wake_req), .O_LP_CLK_ACK(lp_clk_ack),
        .O_LP_RX_ACTIVE_STS(lp_rx_active_sts), .O_LP_LINKERROR(lp_linkerror),
        .I_SW_ACTIVATE_START(wake), .I_SW_LINKERROR_INJECT(1'b0),
        .O_FDI_FSM_STATE(), .O_FDI_LINK_UP(),
        .INT_REQ_LINKRESET(e_reset), .INT_SI0_ID_MISMATCH(e_sid), .INT_MI0_ID_MISMATCH(e_mid),
        .INT_EARLY_RESP_ERR(e_early), .INT_EARLY_WDT_ERR(e_wdt),
        .INT_ACTIVATE_START(), .INT_DEACTIVATE_START(), .INT_FDI_LINK_DOWN(),
        .TIEL_DFT_MODESCAN(1'b0));
endmodule
`default_nettype wire
