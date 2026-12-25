// hbf_link_ctl: the control part of the base die's end of the link.
//
// Bring-up of the FDI, activation of the protocol and the registers are the modules of
// the open core in third_party/tt-oca-harness-aou, used as they are and connected as in
// its AOU_TOP, AOU_CORE_TOP and AOU_CORE. New is what lies between them and the data
// path of this end (hbf_link_rx, hbf_link_tx): the credits that this end gives
// (hbf_link_give) and gets, and the one message that waits to be sent. The bit for a reset by
// software (AOU_CON0) does nothing here: a link that is lost needs rst_n at both ends.
`default_nettype none
module hbf_link_ctl #(
    parameter int PORTS      = 4,
    parameter int RX_AR      = 44,              // places of the receiver, per port, see hbf_link_rx
    parameter int RX_AW      = 44,
    parameter int RX_W       = 168,
    parameter int CREDIT_GAP = 0                // see hbf_link_cfg
) (
    input  wire                 clk,
    input  wire                 rst_n,

    // FDI without its data
    input  wire                 pl_trdy,
    input  wire                 pl_stallreq,
    input  wire  [3:0]          pl_state_sts,
    input  wire                 pl_inband_pres,
    input  wire                 pl_clk_req,
    input  wire                 pl_wake_ack,
    input  wire                 pl_rx_active_req,
    output logic                lp_valid,
    output logic                lp_irdy,
    output logic                lp_stallack,
    output logic [3:0]          lp_state_req,
    output logic                lp_wake_req,
    output logic                lp_clk_ack,
    output logic                lp_rx_active_sts,
    output logic                lp_linkerror,

    // hbf_link_rx
    output logic                rx_flush,       // the link is gone, what comes is no flit
    output logic                rx_open,        // the link has been ready since the last reset
    input  wire  [3:0]          ar_free,
    input  wire  [3:0]          aw_free,
    input  wire  [3:0]          w_free,
    input  wire                 rx_idle,
    input  wire                 rx_pending,
    input  wire                 rx_bad,
    input  wire                 rx_mc_valid,
    input  wire  [1:0]          rx_mc_port,
    input  wire  [2:0]          rx_mc_r,
    input  wire  [1:0]          rx_mc_b,
    input  wire                 grant_valid,
    input  wire  [3:0][2:0]     grant_r,
    input  wire  [3:0][1:0]     grant_b,
    input  wire                 act_valid,
    input  wire  [3:0]          act_op,
    input  wire                 act_prop,
    input  wire  [3:0][25:0]    act_profile,

    // hbf_link_tx
    output logic                tx_enable,
    output logic                tx_forget,
    output logic [3:0][8:0]     r_credit,
    output logic [3:0][4:0]     b_credit,
    output logic                misc_valid,
    output logic [79:0]         misc,
    input  wire                 misc_ready,
    output logic                mc_valid,
    output logic [15:0]         mc,
    input  wire                 mc_ready,
    output logic [7:0]          mc_gap,
    input  wire                 tx_owes,
    input  wire                 tx_busy,
    input  wire                 flit_valid,
    output logic                flit_ready,

    output logic                link_ready,
    output logic                link_down,
    output logic                link_error,
    input  wire                 csr_valid,
    output logic                csr_ready,
    input  wire                 csr_write,
    input  wire  [15:0]         csr_addr,
    input  wire  [31:0]         csr_wdata,
    output logic [31:0]         csr_rdata
);
    localparam logic [3:0] RESET = 4'b0000, LINKRESET = 4'b1001, LINKERROR = 4'b1010, DISABLED = 4'b1100;   // pl_state_sts

    // --------------------------------------------------------- settings, start
    logic        psel, penable, pwrite, pready, wake, mismatch;
    logic [15:0] paddr;
    logic [31:0] pwdata, prdata;
    hbf_link_cfg #(.PORTS(PORTS), .CREDIT_GAP(CREDIT_GAP)) u_cfg (
        .clk, .rst_n, .psel, .penable, .pwrite, .paddr, .pwdata, .pready, .prdata,
        .wake, .pl_state_sts, .ready(link_ready), .down(link_down), .mismatch,
        .csr_valid, .csr_ready, .csr_write, .csr_addr, .csr_wdata, .csr_rdata);

    // --------------------------------------------------------- FDI
    logic active, linkreset, int_start, stall_q, gone, seen;
    AOU_FDI_BRINGUP_CTRL u_fdi (
        .I_CLK(clk), .I_RESETN(rst_n), .I_PL_STATE_STS(pl_state_sts), .I_PL_INBAND_PRES(pl_inband_pres),
        .I_PL_CLK_REQ(pl_clk_req), .I_PL_WAKE_ACK(pl_wake_ack), .I_PL_RX_ACTIVE_REQ(pl_rx_active_req),
        .O_LP_STATE_REQ(lp_state_req), .O_LP_WAKE_REQ(lp_wake_req), .O_LP_CLK_ACK(lp_clk_ack),
        .O_LP_RX_ACTIVE_STS(lp_rx_active_sts), .O_LP_LINKERROR(lp_linkerror),
        .O_INT_FSM_IN_ACTIVE(active), .I_AOU_REQ_LINKRESET(linkreset), .I_INT_ACTIVATE_START(int_start),
        .I_SW_ACTIVATE_START(wake), .I_SW_LINKERROR_INJECT(1'b0), .I_SW_RESET(1'b0), .O_FSM_STATE(), .O_LINK_UP());
    AOU_TX_FDI_IF #(.FDI_DATA_WD(2048)) u_if (          // the data go straight from hbf_link_tx to the pins
        .I_CLK(clk), .I_RESETN(rst_n), .I_HW_RESETN(rst_n),
        .I_AOU_TX_FLIT_DATA_VALID(flit_valid), .I_AOU_TX_FLIT_DATA('0), .O_AOU_TX_FLIT_READY(flit_ready),
        .I_FDI_PL_TRDY(pl_trdy), .I_FDI_PL_STALLREQ(stall_q), .I_FDI_PL_STALLREQ_LIVE(pl_stallreq), .I_FDI_PL_STATE_STS(pl_state_sts),
        .O_FDI_LP_DATA(), .O_FDI_LP_VALID(lp_valid), .O_FDI_LP_IRDY(lp_irdy), .O_FDI_LP_STALLACK(lp_stallack));

    // a link that was given up may still deliver flits: throw them away until it is there again
    assign gone = pl_state_sts == LINKERROR || pl_state_sts == LINKRESET || pl_state_sts == DISABLED;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            stall_q  <= 1'b0;
            rx_open  <= 1'b0;
            seen     <= 1'b0;
            rx_flush <= 1'b0;
        end else begin
            stall_q <= pl_stallreq;
            rx_open <= rx_open || link_ready;
            if (gone || pl_state_sts == RESET) seen <= 1'b0;
            else if (active)                   seen <= 1'b1;
            rx_flush <= gone || (seen && !active);
        end

    // --------------------------------------------------------- activation
    logic             start, stop, force_stop, prop, int_go, int_stop, int_down, enabled, disabled, leaving, count, req_give, rsp_give, rsp_go;
    logic             av, ar, ap, prof_we, e_act, e_deact, e_msg, e_crd;
    logic [2:0]       t_stop, t_ack, t_crd;
    logic [3:0]       ao, e_info;
    logic [3:0][25:0] prof;
    AOU_ACTIVATION_CTRL u_act (
        .I_CLK(clk), .I_RESETN(rst_n), .I_UCIE_INIT_DONE(active), .I_ACTIVATE_START(start),
        .I_ACTMSG_ACTIVATION_OP(act_op), .I_ACTMSG_PROPERTYREQ(act_prop), .I_ACTMSG_VALID(act_valid), .I_ACTMSG_PROFILE(act_profile),
        .O_PROFILE_RMT(prof), .O_PROFILE_RMT_WE(prof_we),
        .O_ACTMSG_ACTIVATION_OP(ao), .O_ACTMSG_PROPERTYREQ(ap), .O_ACTMSG_VALID(av), .I_ACTMSG_READY(ar),
        .I_DEACTIVATE_TIME_OUT_VALUE(t_stop), .I_DEACTIVATE_START(stop), .I_DEACTIVATE_FORCE(force_stop),
        .I_TX_PENDING(tx_busy || tx_owes), .I_TX_AXI_TR_PENDING(tx_owes),
        .I_SLV_BUS_CLEANY_COMPLETE(1'b1), .I_SLV_REQ_ACCEPT(1'b0),          // this end asks for nothing
        .I_AOU_RX_FIFO_PENDING(rx_pending), .I_CRDTGRANT_VALID(grant_valid),
        .I_ACK_TIME_OUT_VALUE(t_ack), .I_MSGCREDIT_TIME_OUT_VALUE(t_crd),
        .O_ACT_ACK_ERR(e_act), .O_DEACT_ACK_ERR(e_deact), .O_INVALID_ACTMSG_INFO(e_info), .O_INVALID_ACTMSG_ERR(e_msg), .O_MSGCREDIT_ERR(e_crd),
        .O_CRD_COUNT_EN(count), .O_REQ_CRD_ADVERTISE_EN(req_give), .O_TX_REQ_CREDITED_MESSAGE_EN(), .O_RSP_CRD_ADVERTISE_EN(rsp_give),
        .O_TX_RSP_CREDITED_MESSAGE_EN(rsp_go), .O_STATUS_DISABLED(disabled), .O_RP_MAP_LOCK(), .O_STATUS_ENABLED(enabled),
        .O_STATUS_DEACTIVATE(leaving), .O_INT_ACTIVATE_START(int_go), .O_INT_DEACTIVATE_START(int_stop), .O_INT_FDI_LINK_DOWN(int_down),
        .O_DEACTIVATE_PROPERTY(prop));

    // --------------------------------------------------------- credits we give
    logic [3:0]  q_ar, q_aw, q_w;
    logic        gv, mv;
    logic [79:0] act_m, crd_m;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {q_ar, q_aw, q_w} <= '0;
        else        {q_ar, q_aw, q_w} <= enabled || leaving ? {ar_free, aw_free, w_free} : '0;
    hbf_link_give #(.PORTS(PORTS), .RX_AR(RX_AR), .RX_AW(RX_AW), .RX_W(RX_W)) u_give (
        .clk, .rst_n, .none(disabled), .req_on(req_give), .rsp_on(rsp_give), .ar_free(q_ar), .aw_free(q_aw), .w_free(q_w),
        .grant(gv), .grant_m(crd_m), .mc_valid, .mc, .mc_ready);

    // --------------------------------------------------------- the message that waits: activation first, then the CrdtGrant
    assign act_m = 80'({ao[2:0], ap, 4'd0, 4'd0, 3'b010, ao[3]});           // our own profile is 0: nothing else to say
    assign misc_valid = av || mv;
    assign misc       = av ? act_m : crd_m;
    assign ar         = misc_ready && av;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) mv <= 1'b0;
        else        mv <= !disabled && (gv || (mv && !(misc_ready && !av)));

    // --------------------------------------------------------- credits we get
    function automatic logic [7:0] granules(input logic [2:0] c);
        return c == 3'd0 ? 8'd0 : c == 3'd1 ? 8'd1 : 8'd1 << c;             // 0 1 4 8 16 32 64 128
    endfunction
    function automatic logic [3:0] messages(input logic [1:0] c);
        return 4'(granules({1'b0, c}));
    endfunction
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            r_credit  <= '0;
            b_credit  <= '0;
            tx_enable <= 1'b0;
        end else begin
            for (int p = 0; p < 4; p++) begin
                automatic logic one = count && rx_mc_valid && rx_mc_port == 2'(p);
                automatic logic all = count && grant_valid;
                r_credit[p] <= 9'(granules(rx_mc_r & {3{one}})) + 9'(granules(grant_r[p] & {3{all}}));
                b_credit[p] <= 5'(messages(rx_mc_b & {2{one}})) + 5'(messages(grant_b[p] & {2{all}}));
            end
            tx_enable <= rsp_go;
        end
    assign tx_forget = disabled;

    // --------------------------------------------------------- registers, errors
    logic r_act, r_deact, r_msg, r_crd;
    assign linkreset = r_act || r_deact || r_msg || r_crd;                  // not maskable (hbf_link_cfg)
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) link_error <= 1'b0;
        else        link_error <= linkreset || lp_linkerror || rx_bad || mismatch;
    AOU_CORE_SFR #(.APB_ADDR_WD(32)) u_sfr (
        .I_PCLK(clk), .I_PRESETN(rst_n), .I_PSEL(psel), .I_PENABLE(penable), .I_PADDR(32'(paddr)), .I_PWRITE(pwrite), .I_PWDATA(pwdata),
        .O_PRDATA(prdata), .O_PREADY(pready), .I_IP_VERSION_MAJOR_VERSION(16'd1), .I_IP_VERSION_MINOR_VERSION(16'd0),
        .O_AOU_CON0_AOU_SW_RESET(), .O_AOU_CON0_DEACTIVATE_FORCE(force_stop), .O_AOU_CON0_TX_LP_MODE_THRESHOLD(mc_gap),
        .I_AOU_INIT_INT_DEACTIVATE_PROPERTY(prop), .I_AOU_INIT_MST_TR_COMPLETE(rx_idle), .I_AOU_INIT_SLV_TR_COMPLETE(1'b1),
        .I_AOU_INIT_INT_ACTIVATE_START_SET(int_go), .I_AOU_INIT_INT_DEACTIVATE_START_SET(int_stop), .I_AOU_INIT_INT_FDI_LINK_DOWN_SET(int_down),
        .I_AOU_INIT_ACTIVATE_STATE_DISABLED(disabled), .I_AOU_INIT_ACTIVATE_STATE_ENABLED(enabled),
        .O_AOU_INIT_DEACTIVATE_TIME_OUT_VALUE(t_stop), .O_AOU_INIT_DEACTIVATE_START(stop), .O_AOU_INIT_ACTIVATE_START(start),
        .O_LP_LINKRESET_ACK_TIME_OUT_VALUE(t_ack), .O_LP_LINKRESET_MSGCREDIT_TIME_OUT_VALUE(t_crd),
        .I_LP_LINKRESET_ACT_ACK_ERR_SET(e_act), .I_LP_LINKRESET_DEACT_ACK_ERR_SET(e_deact), .I_LP_LINKRESET_MSGCREDIT_ERR_SET(e_crd),
        .I_LP_LINKRESET_INVALID_ACTMSG_ERR_SET(e_msg), .I_LP_LINKRESET_INVALID_ACTMSG_INFO(e_info),
        .O_AOU_INTERRUPT_MASK_INT_REQ_LINKRESET_ACT_ACK_MASK(), .O_AOU_INTERRUPT_MASK_INT_REQ_LINKRESET_DEACT_ACK_MASK(),
        .O_AOU_INTERRUPT_MASK_INT_REQ_LINKRESET_INVALID_ACTMSG_MASK(),
        .O_AOU_INTERRUPT_MASK_INT_REQ_LINKRESET_MSGCREDIT_TIMEOUT_MASK(), .O_AOU_INTERRUPT_MASK_INT_FDI_LINK_DOWN_MASK(),
        .O_ACT_ACK_ERR(r_act), .O_DEACT_ACK_ERR(r_deact), .O_INVALID_ACTMSG_ERR(r_msg), .O_MSGCREDIT_ERR(r_crd),
        .INT_ACTIVATE_START(int_start), .INT_FDI_LINK_DOWN(), .I_PROFILE_RMT(prof), .I_PROFILE_RMT_WE(prof_we),
        // functions of the open core that this end does not have: other widths, planes in another order, early answers,
        // parts of bursts, a check of the IDs
        .I_DEST_RP_DUP(1'b0), .I_DEST_RP_LOCK(1'b1),
        .I_ERROR_INFO_RP0_SPLIT_BID_MISMATCH_INFO('0), .I_ERROR_INFO_RP0_RID_MISMATCH_INFO('0),
        .I_ERROR_INFO_RP0_SPLIT_BID_MISMATCH_ERR_SET('0), .I_ERROR_INFO_RP0_RID_MISMATCH_ERR_SET('0),
        .I_WRITE_EARLY_RESPONSE_RP0_WDT_TRANS_TIMEOUT_ERR('0), .I_WRITE_EARLY_RESPONSE_RP0_WRITE_RESP_DONE('0),
        .I_WRITE_EARLY_RESPONSE_RP0_WRITE_RESP_ERR_SET('0), .I_WRITE_EARLY_RESPONSE_RP0_WRITE_RESP_ERR_TYPE_INFO('0),
        .I_WRITE_EARLY_RESPONSE_RP0_WRITE_RESP_ERR_ID_INFO('0), .I_AXI_SLV_ID_MISMATCH_ERR_RP0_AXI_SLV_BID_MISMATCH_INFO('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP0_AXI_SLV_RID_MISMATCH_INFO('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP0_AXI_SLV_BID_MISMATCH_ERR_SET('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP0_AXI_SLV_RID_MISMATCH_ERR_SET('0), .I_ERROR_INFO_RP1_SPLIT_BID_MISMATCH_INFO('0),
        .I_ERROR_INFO_RP1_RID_MISMATCH_INFO('0), .I_ERROR_INFO_RP1_SPLIT_BID_MISMATCH_ERR_SET('0),
        .I_ERROR_INFO_RP1_RID_MISMATCH_ERR_SET('0), .I_WRITE_EARLY_RESPONSE_RP1_WDT_TRANS_TIMEOUT_ERR('0),
        .I_WRITE_EARLY_RESPONSE_RP1_WRITE_RESP_DONE('0), .I_WRITE_EARLY_RESPONSE_RP1_WRITE_RESP_ERR_SET('0),
        .I_WRITE_EARLY_RESPONSE_RP1_WRITE_RESP_ERR_TYPE_INFO('0), .I_WRITE_EARLY_RESPONSE_RP1_WRITE_RESP_ERR_ID_INFO('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP1_AXI_SLV_BID_MISMATCH_INFO('0), .I_AXI_SLV_ID_MISMATCH_ERR_RP1_AXI_SLV_RID_MISMATCH_INFO('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP1_AXI_SLV_BID_MISMATCH_ERR_SET('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP1_AXI_SLV_RID_MISMATCH_ERR_SET('0), .I_ERROR_INFO_RP2_SPLIT_BID_MISMATCH_INFO('0),
        .I_ERROR_INFO_RP2_RID_MISMATCH_INFO('0), .I_ERROR_INFO_RP2_SPLIT_BID_MISMATCH_ERR_SET('0),
        .I_ERROR_INFO_RP2_RID_MISMATCH_ERR_SET('0), .I_WRITE_EARLY_RESPONSE_RP2_WDT_TRANS_TIMEOUT_ERR('0),
        .I_WRITE_EARLY_RESPONSE_RP2_WRITE_RESP_DONE('0), .I_WRITE_EARLY_RESPONSE_RP2_WRITE_RESP_ERR_SET('0),
        .I_WRITE_EARLY_RESPONSE_RP2_WRITE_RESP_ERR_TYPE_INFO('0), .I_WRITE_EARLY_RESPONSE_RP2_WRITE_RESP_ERR_ID_INFO('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP2_AXI_SLV_BID_MISMATCH_INFO('0), .I_AXI_SLV_ID_MISMATCH_ERR_RP2_AXI_SLV_RID_MISMATCH_INFO('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP2_AXI_SLV_BID_MISMATCH_ERR_SET('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP2_AXI_SLV_RID_MISMATCH_ERR_SET('0), .I_ERROR_INFO_RP3_SPLIT_BID_MISMATCH_INFO('0),
        .I_ERROR_INFO_RP3_RID_MISMATCH_INFO('0), .I_ERROR_INFO_RP3_SPLIT_BID_MISMATCH_ERR_SET('0),
        .I_ERROR_INFO_RP3_RID_MISMATCH_ERR_SET('0), .I_WRITE_EARLY_RESPONSE_RP3_WDT_TRANS_TIMEOUT_ERR('0),
        .I_WRITE_EARLY_RESPONSE_RP3_WRITE_RESP_DONE('0), .I_WRITE_EARLY_RESPONSE_RP3_WRITE_RESP_ERR_SET('0),
        .I_WRITE_EARLY_RESPONSE_RP3_WRITE_RESP_ERR_TYPE_INFO('0), .I_WRITE_EARLY_RESPONSE_RP3_WRITE_RESP_ERR_ID_INFO('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP3_AXI_SLV_BID_MISMATCH_INFO('0), .I_AXI_SLV_ID_MISMATCH_ERR_RP3_AXI_SLV_RID_MISMATCH_INFO('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP3_AXI_SLV_BID_MISMATCH_ERR_SET('0),
        .I_AXI_SLV_ID_MISMATCH_ERR_RP3_AXI_SLV_RID_MISMATCH_ERR_SET('0),
        .O_PSLVERR(), .O_AOU_CON0_RP3_ERROR_INFO_ACCESS_EN(), .O_AOU_CON0_RP2_ERROR_INFO_ACCESS_EN(),
        .O_AOU_CON0_RP1_ERROR_INFO_ACCESS_EN(), .O_AOU_CON0_RP0_ERROR_INFO_ACCESS_EN(), .O_AOU_CON0_RP3_AXI_AGGREGATOR_EN(),
        .O_AOU_CON0_RP2_AXI_AGGREGATOR_EN(), .O_AOU_CON0_RP1_AXI_AGGREGATOR_EN(), .O_AOU_CON0_RP0_AXI_AGGREGATOR_EN(),
        .O_AOU_CON0_TX_LP_MODE(), .O_AOU_INTERRUPT_MASK_INT_EARLY_RESP_MASK(), .O_AOU_INTERRUPT_MASK_INT_EARLY_WDT_MASK(),
        .O_AOU_INTERRUPT_MASK_INT_MI0_ID_MISMATCH_MASK(), .O_AOU_INTERRUPT_MASK_INT_SI0_ID_MISMATCH_MASK(), .O_DEST_RP_RP3_DEST(),
        .O_DEST_RP_RP2_DEST(), .O_DEST_RP_RP1_DEST(), .O_DEST_RP_RP0_DEST(), .O_PRIOR_RP_AXI_AXI_QOS_TO_NP(),
        .O_PRIOR_RP_AXI_AXI_QOS_TO_HP(), .O_PRIOR_RP_AXI_RP3_PRIOR(), .O_PRIOR_RP_AXI_RP2_PRIOR(), .O_PRIOR_RP_AXI_RP1_PRIOR(),
        .O_PRIOR_RP_AXI_RP0_PRIOR(), .O_PRIOR_RP_AXI_ARB_MODE(), .O_PRIOR_TIMER_TIMER_RESOLUTION(),
        .O_PRIOR_TIMER_TIMER_THRESHOLD(), .O_AXI_SPLIT_TR_RP0_MAX_AWBURSTLEN(), .O_AXI_SPLIT_TR_RP0_MAX_ARBURSTLEN(),
        .O_WRITE_EARLY_RESPONSE_WDT_THRESHOLD(), .O_WRITE_EARLY_RESPONSE_RP0_EARLY_BRESP_EN(),
        .O_WRITE_EARLY_RESPONSE_RP0_EARLY_ALWAYS_EN(), .O_WRITE_EARLY_RESPONSE_RP0_WDT_EN(),
        .O_AXI_ERROR_INFO0_RP0_DEBUG_UPPER_ADDR(), .O_AXI_ERROR_INFO1_RP0_DEBUG_LOWER_ADDR(), .O_AXI_SPLIT_TR_RP1_MAX_AWBURSTLEN(),
        .O_AXI_SPLIT_TR_RP1_MAX_ARBURSTLEN(), .O_WRITE_EARLY_RESPONSE_RP1_EARLY_BRESP_EN(),
        .O_WRITE_EARLY_RESPONSE_RP1_EARLY_ALWAYS_EN(), .O_WRITE_EARLY_RESPONSE_RP1_WDT_EN(),
        .O_AXI_ERROR_INFO0_RP1_DEBUG_UPPER_ADDR(), .O_AXI_ERROR_INFO1_RP1_DEBUG_LOWER_ADDR(), .O_AXI_SPLIT_TR_RP2_MAX_AWBURSTLEN(),
        .O_AXI_SPLIT_TR_RP2_MAX_ARBURSTLEN(), .O_WRITE_EARLY_RESPONSE_RP2_EARLY_BRESP_EN(),
        .O_WRITE_EARLY_RESPONSE_RP2_EARLY_ALWAYS_EN(), .O_WRITE_EARLY_RESPONSE_RP2_WDT_EN(),
        .O_AXI_ERROR_INFO0_RP2_DEBUG_UPPER_ADDR(), .O_AXI_ERROR_INFO1_RP2_DEBUG_LOWER_ADDR(), .O_AXI_SPLIT_TR_RP3_MAX_AWBURSTLEN(),
        .O_AXI_SPLIT_TR_RP3_MAX_ARBURSTLEN(), .O_WRITE_EARLY_RESPONSE_RP3_EARLY_BRESP_EN(),
        .O_WRITE_EARLY_RESPONSE_RP3_EARLY_ALWAYS_EN(), .O_WRITE_EARLY_RESPONSE_RP3_WDT_EN(),
        .O_AXI_ERROR_INFO0_RP3_DEBUG_UPPER_ADDR(), .O_AXI_ERROR_INFO1_RP3_DEBUG_LOWER_ADDR(), .O_AXI_SLV_ID_MISMATCH_RP0_EN(),
        .O_AXI_SLV_ID_MISMATCH_RP1_EN(), .O_AXI_SLV_ID_MISMATCH_RP2_EN(), .O_AXI_SLV_ID_MISMATCH_RP3_EN(), .O_RP0_TX_RP_SEL(),
        .O_RP1_TX_RP_SEL(), .O_RP2_TX_RP_SEL(), .O_RP3_TX_RP_SEL(), .O_ASYMMETRIC_RP_EN(), .O_RID_MISMATCH_ERROR(),
        .O_SPLIT_BID_MISMATCH_ERROR(), .O_AXI_SLV_RID_MISMATCH_ERROR(), .O_AXI_SLV_BID_MISMATCH_ERROR(), .ERR_EARLY_RESP_ERR(),
        .ERR_EARLY_WDT_ERR(), .INT_DEACTIVATE_START(), .O_PROFILE_CFG()
    );
endmodule
`default_nettype wire
