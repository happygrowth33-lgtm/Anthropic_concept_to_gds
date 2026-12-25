// hbf_link_dev: base-die end of one HBF channel's UCIe link.
//
// The UCIe FDI on one side, four AXI manager ports towards the base-die logic on
// the other. All AXI signals pass a register slice.
`default_nettype none
module hbf_link_dev #(
    parameter int PORTS = 4,
    parameter int RX_AR = 44,                   // read requests buffered per port
    parameter int RX_AW = 44,                   // write requests
    parameter int RX_W  = 960,                  // write data, 5-byte granules, 14 per beat
    parameter int RD_MO = 64,                   // read bursts in service at a port: the 64 page
                                                // slots of an hbf_rd_lane
    parameter int WR_MO = 32,
    parameter int CREDIT_GAP = 0                // see hbf_link_cfg
) (
    input  wire                      clk,
    input  wire                      rst_n,

    output logic [PORTS-1:0]         ar_valid,
    input  wire  [PORTS-1:0]         ar_ready,
    output logic [PORTS-1:0][13:0]   ar_id,
    output logic [PORTS-1:0][35:0]   ar_addr,
    output logic [PORTS-1:0][7:0]    ar_len,
    output logic [PORTS-1:0][8:0]    ar_user,
    input  wire  [PORTS-1:0]         r_valid,
    output logic [PORTS-1:0]         r_ready,
    input  wire  [PORTS-1:0][13:0]   r_id,
    input  wire  [PORTS-1:0][511:0]  r_data,
    input  wire  [PORTS-1:0][2:0]    r_resp,
    input  wire  [PORTS-1:0]         r_last,
    input  wire  [PORTS-1:0][8:0]    r_user,
    output logic [PORTS-1:0]         aw_valid,
    input  wire  [PORTS-1:0]         aw_ready,
    output logic [PORTS-1:0][13:0]   aw_id,
    output logic [PORTS-1:0][35:0]   aw_addr,
    output logic [PORTS-1:0][7:0]    aw_len,
    output logic [PORTS-1:0][8:0]    aw_user,
    output logic [PORTS-1:0]         w_valid,
    input  wire  [PORTS-1:0]         w_ready,
    output logic [PORTS-1:0][511:0]  w_data,
    output logic [PORTS-1:0]         w_last,
    input  wire  [PORTS-1:0]         b_valid,
    output logic [PORTS-1:0]         b_ready,
    input  wire  [PORTS-1:0][13:0]   b_id,
    input  wire  [PORTS-1:0][2:0]    b_resp,
    input  wire  [PORTS-1:0][8:0]    b_user,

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
    // The base die never asks for anything, so no response ever arrives here.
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
            .i_valid(arv[p]), .i_ready(arr[p]), .i_data({ari[p], ara[p], arn[p], aru[p]}),
            .o_valid(ar_valid[p]), .o_ready(ar_ready[p]), .o_data({ar_id[p], ar_addr[p], ar_len[p], ar_user[p]}));
        hbf_link_slice #(.W(14+36+8+9)) u_aw (.clk, .rst_n,
            .i_valid(awv[p]), .i_ready(awr[p]), .i_data({awi[p], awa[p], awn[p], awu[p]}),
            .o_valid(aw_valid[p]), .o_ready(aw_ready[p]), .o_data({aw_id[p], aw_addr[p], aw_len[p], aw_user[p]}));
        hbf_link_slice #(.W(512+1)) u_w (.clk, .rst_n,
            .i_valid(wv[p]), .i_ready(wr[p]), .i_data({wd[p], wl[p]}),
            .o_valid(w_valid[p]), .o_ready(w_ready[p]), .o_data({w_data[p], w_last[p]}));
        hbf_link_slice #(.W(14+512+3+1+9)) u_r (.clk, .rst_n,
            .i_valid(r_valid[p]), .i_ready(r_ready[p]), .i_data({r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]}),
            .o_valid(rv[p]), .o_ready(rr[p]), .o_data({ri[p], rd[p], rs[p], rl[p], ru[p]}));
        hbf_link_slice #(.W(14+3+9)) u_b (.clk, .rst_n,
            .i_valid(b_valid[p]), .i_ready(b_ready[p]), .i_data({b_id[p], b_resp[p], b_user[p]}),
            .o_valid(bv[p]), .o_ready(br[p]), .o_data({bi[p], bs[p], bu[p]}));
    end

    hbf_link_core #(.PORTS(PORTS), .RX_AR(RX_AR), .RX_AW(RX_AW), .RX_W(RX_W), .RX_R(ONE_BEAT), .RX_B(ONE_MSG),
                    .RD_MO(RD_MO), .WR_MO(WR_MO), .CREDIT_GAP(CREDIT_GAP)) u_core (
        .clk, .rst_n,
        .s_ar_valid('0), .s_ar_ready(), .s_ar_id('0), .s_ar_addr('0), .s_ar_len('0), .s_ar_user('0),
        .s_r_valid(), .s_r_ready('0), .s_r_id(), .s_r_data(), .s_r_resp(), .s_r_last(), .s_r_user(),
        .s_aw_valid('0), .s_aw_ready(), .s_aw_id('0), .s_aw_addr('0), .s_aw_len('0), .s_aw_user('0),
        .s_w_valid('0), .s_w_ready(), .s_w_data('0), .s_w_last('0),
        .s_b_valid(), .s_b_ready('0), .s_b_id(), .s_b_resp(), .s_b_user(),
        .m_ar_valid(arv), .m_ar_ready(arr), .m_ar_id(ari), .m_ar_addr(ara), .m_ar_len(arn), .m_ar_user(aru),
        .m_r_valid(rv), .m_r_ready(rr), .m_r_id(ri), .m_r_data(rd), .m_r_resp(rs), .m_r_last(rl), .m_r_user(ru),
        .m_aw_valid(awv), .m_aw_ready(awr), .m_aw_id(awi), .m_aw_addr(awa), .m_aw_len(awn), .m_aw_user(awu),
        .m_w_valid(wv), .m_w_ready(wr), .m_w_data(wd), .m_w_last(wl),
        .m_b_valid(bv), .m_b_ready(br), .m_b_id(bi), .m_b_resp(bs), .m_b_user(bu),
        .pl_valid, .pl_data, .pl_flit_cancel, .pl_trdy, .pl_stallreq, .pl_state_sts, .pl_inband_pres, .pl_clk_req,
        .pl_wake_ack, .pl_rx_active_req, .lp_valid, .lp_irdy, .lp_data, .lp_stallack, .lp_state_req, .lp_wake_req,
        .lp_clk_ack, .lp_rx_active_sts, .lp_linkerror,
        .link_ready, .link_down, .link_error,
        .csr_valid, .csr_ready, .csr_write, .csr_addr, .csr_wdata, .csr_rdata);
endmodule
`default_nettype wire
