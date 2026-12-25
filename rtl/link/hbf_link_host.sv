// hbf_link_host: NPU end of one HBF channel's UCIe link.
//
// Four AXI subordinate ports for four hbf_rd_lane (and for whoever writes), the
// UCIe FDI on the other side. All AXI signals pass a register slice; the reads
// and writes stay inside the link until the base die has agreed to start.
`default_nettype none
module hbf_link_host #(
    parameter int PORTS = 4,
    parameter int RX_R  = 960,                  // read data buffer per port, 5-byte granules, 14 per beat
    parameter int RX_B  = 44,                   // write responses per port
    parameter int CREDIT_GAP = 0                // see hbf_link_cfg
) (
    input  wire                      clk,
    input  wire                      rst_n,

    input  wire  [PORTS-1:0]         ar_valid,
    output logic [PORTS-1:0]         ar_ready,
    input  wire  [PORTS-1:0][13:0]   ar_id,
    input  wire  [PORTS-1:0][35:0]   ar_addr,
    input  wire  [PORTS-1:0][7:0]    ar_len,
    input  wire  [PORTS-1:0][8:0]    ar_user,
    output logic [PORTS-1:0]         r_valid,
    input  wire  [PORTS-1:0]         r_ready,
    output logic [PORTS-1:0][13:0]   r_id,
    output logic [PORTS-1:0][511:0]  r_data,
    output logic [PORTS-1:0][2:0]    r_resp,
    output logic [PORTS-1:0]         r_last,
    output logic [PORTS-1:0][8:0]    r_user,
    input  wire  [PORTS-1:0]         aw_valid,
    output logic [PORTS-1:0]         aw_ready,
    input  wire  [PORTS-1:0][13:0]   aw_id,
    input  wire  [PORTS-1:0][35:0]   aw_addr,
    input  wire  [PORTS-1:0][7:0]    aw_len,
    input  wire  [PORTS-1:0][8:0]    aw_user,
    input  wire  [PORTS-1:0]         w_valid,
    output logic [PORTS-1:0]         w_ready,
    input  wire  [PORTS-1:0][511:0]  w_data,
    input  wire  [PORTS-1:0]         w_last,
    output logic [PORTS-1:0]         b_valid,
    input  wire  [PORTS-1:0]         b_ready,
    output logic [PORTS-1:0][13:0]   b_id,
    output logic [PORTS-1:0][2:0]    b_resp,
    output logic [PORTS-1:0][8:0]    b_user,

    // UCIe FDI towards the die-to-die adapter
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

    output logic                     link_ready,
    output logic                     link_down,
    output logic                     link_error,
    input  wire                      csr_valid,
    output logic                     csr_ready,
    input  wire                      csr_write,
    input  wire  [15:0]              csr_addr,
    input  wire  [31:0]              csr_wdata,
    output logic [31:0]              csr_rdata
);
    // The base die never asks for anything, so the buffers for requests that
    // arrive hold just one message each.
    localparam int ONE_MSG  = 2;                // smallest FIFO the core can build
    localparam int ONE_BEAT = 48;               // granules: one flit

    logic [PORTS-1:0]        arv, arr, rv, rr, rl, awv, awr, wv, wr, wl, bv, br;
    logic [PORTS-1:0][13:0]  ari, ri, awi, bi;
    logic [PORTS-1:0][35:0]  ara, awa;
    logic [PORTS-1:0][7:0]   arn, awn;
    logic [PORTS-1:0][8:0]   aru, ru, awu, bu;
    logic [PORTS-1:0][2:0]   rs, bs;
    logic [PORTS-1:0][511:0] rd, wd;

    for (genvar p = 0; p < PORTS; p++) begin : port
        hbf_link_slice #(.W(14+36+8+9)) u_ar (.clk, .rst_n,
            .i_valid(ar_valid[p]), .i_ready(ar_ready[p]), .i_data({ar_id[p], ar_addr[p], ar_len[p], ar_user[p]}),
            .o_valid(arv[p]), .o_ready(arr[p]), .o_data({ari[p], ara[p], arn[p], aru[p]}));
        hbf_link_slice #(.W(14+36+8+9)) u_aw (.clk, .rst_n,
            .i_valid(aw_valid[p]), .i_ready(aw_ready[p]), .i_data({aw_id[p], aw_addr[p], aw_len[p], aw_user[p]}),
            .o_valid(awv[p]), .o_ready(awr[p]), .o_data({awi[p], awa[p], awn[p], awu[p]}));
        hbf_link_slice #(.W(512+1)) u_w (.clk, .rst_n,
            .i_valid(w_valid[p]), .i_ready(w_ready[p]), .i_data({w_data[p], w_last[p]}),
            .o_valid(wv[p]), .o_ready(wr[p]), .o_data({wd[p], wl[p]}));
        hbf_link_slice #(.W(14+512+3+1+9)) u_r (.clk, .rst_n,
            .i_valid(rv[p]), .i_ready(rr[p]), .i_data({ri[p], rd[p], rs[p], rl[p], ru[p]}),
            .o_valid(r_valid[p]), .o_ready(r_ready[p]), .o_data({r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]}));
        hbf_link_slice #(.W(14+3+9)) u_b (.clk, .rst_n,
            .i_valid(bv[p]), .i_ready(br[p]), .i_data({bi[p], bs[p], bu[p]}),
            .o_valid(b_valid[p]), .o_ready(b_ready[p]), .o_data({b_id[p], b_resp[p], b_user[p]}));
    end

    hbf_link_core #(.PORTS(PORTS), .RX_AR(ONE_MSG), .RX_AW(ONE_MSG), .RX_W(ONE_BEAT), .RX_R(RX_R), .RX_B(RX_B),
                    .RD_MO(ONE_MSG), .WR_MO(ONE_MSG), .CREDIT_GAP(CREDIT_GAP)) u_core (
        .clk, .rst_n,
        .s_ar_valid(arv), .s_ar_ready(arr), .s_ar_id(ari), .s_ar_addr(ara), .s_ar_len(arn), .s_ar_user(aru),
        .s_r_valid(rv), .s_r_ready(rr), .s_r_id(ri), .s_r_data(rd), .s_r_resp(rs), .s_r_last(rl), .s_r_user(ru),
        .s_aw_valid(awv), .s_aw_ready(awr), .s_aw_id(awi), .s_aw_addr(awa), .s_aw_len(awn), .s_aw_user(awu),
        .s_w_valid(wv), .s_w_ready(wr), .s_w_data(wd), .s_w_last(wl),
        .s_b_valid(bv), .s_b_ready(br), .s_b_id(bi), .s_b_resp(bs), .s_b_user(bu),
        .m_ar_valid(), .m_ar_ready('0), .m_ar_id(), .m_ar_addr(), .m_ar_len(), .m_ar_user(),
        .m_r_valid('0), .m_r_ready(), .m_r_id('0), .m_r_data('0), .m_r_resp('0), .m_r_last('0), .m_r_user('0),
        .m_aw_valid(), .m_aw_ready('0), .m_aw_id(), .m_aw_addr(), .m_aw_len(), .m_aw_user(),
        .m_w_valid(), .m_w_ready('0), .m_w_data(), .m_w_last(),
        .m_b_valid('0), .m_b_ready(), .m_b_id('0), .m_b_resp('0), .m_b_user('0),
        .pl_valid, .pl_data, .pl_flit_cancel, .pl_trdy, .pl_stallreq, .pl_state_sts, .pl_inband_pres, .pl_clk_req,
        .pl_wake_ack, .pl_rx_active_req, .lp_valid, .lp_irdy, .lp_data, .lp_stallack, .lp_state_req, .lp_wake_req,
        .lp_clk_ack, .lp_rx_active_sts, .lp_linkerror,
        .link_ready, .link_down, .link_error,
        .csr_valid, .csr_ready, .csr_write, .csr_addr, .csr_wdata, .csr_rdata);
endmodule
`default_nettype wire
