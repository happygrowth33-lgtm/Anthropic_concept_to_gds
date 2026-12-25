// hbf_link_dev: base-die end of one HBF channel's UCIe link.
//
// The UCIe FDI on one side, four AXI manager ports towards the base-die logic on the
// other. The messages on the link are those of hbf_link_core at the NPU (AXI over UCIe,
// Basic Profile, the additions of HBF in the free bits). The data path is our own: the
// open core keeps its buffers in 200,000 flip-flops, because it must take any message of
// any width. The base die only receives read requests, write requests and beats of 64
// bytes without strobes, only sends beats of 64 bytes and write responses, and has
// memories for what must wait:
//
//   flits in  -> hbf_link_rx -> hbf_link_rxq -> AR, AW
//                            -> hbf_link_rxw -> W
//   flits out <- hbf_link_tx <- R, B
//   hbf_link_ctl: bring-up, activation, registers (modules of the open core); credits, hbf_link_give
//
// AXI outputs come from the output registers of memories, AXI inputs go into registers.
// Data of a write burst are offered only when its address is or was on offer. Open
// writes are not limited here, open reads to RD_MO per port.
`default_nettype none
module hbf_link_dev #(
    parameter int PORTS = 4,
    parameter int RX_AR = 44,                   // read requests buffered per port
    parameter int RX_AW = 44,                   // write requests
    parameter int RX_W  = 960,                  // write data, 5-byte granules, 14 per beat
    parameter int RD_MO = 64,                   // read bursts in service at a port: the 64 page
                                                // slots of an hbf_rd_lane
    parameter int WR_MO = 0,                    // no longer used: there is no limit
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
    // the parts below always have four ports; those that are not there stay silent, because the other end gets no credits for them
    logic [3:0]           arv, awv, wv, wl, arr, awr, wr, rv, rr, rl, bv, br;
    logic [3:0][13:0]     ari, awi, ri, bi;
    logic [3:0][35:0]     ara, awa;
    logic [3:0][7:0]      arn, awn;
    logic [3:0][8:0]      aru, awu, ru, bu;
    logic [3:0][511:0]    wd, rd;
    logic [3:0][2:0]      rs, bs;
    for (genvar p = 0; p < 4; p++) begin : port
        if (p < PORTS) begin : on
            assign ar_valid[p] = arv[p];
            assign aw_valid[p] = awv[p];
            assign w_valid[p]  = wv[p];
            assign {ar_id[p], ar_addr[p], ar_len[p], ar_user[p]} = {ari[p], ara[p], arn[p], aru[p]};
            assign {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]} = {awi[p], awa[p], awn[p], awu[p]};
            assign {w_data[p], w_last[p]} = {wd[p], wl[p]};
            assign {arr[p], awr[p], wr[p], rv[p], bv[p]} = {ar_ready[p], aw_ready[p], w_ready[p], r_valid[p], b_valid[p]};
            assign {r_ready[p], b_ready[p]} = {rr[p], br[p]};
            assign {ri[p], rd[p], rs[p], rl[p], ru[p]} = {r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]};
            assign {bi[p], bs[p], bu[p]} = {b_id[p], b_resp[p], b_user[p]};
        end else begin : off
            assign {arr[p], awr[p], wr[p], rv[p], bv[p]} = '0;
            assign {ri[p], rd[p], rs[p], rl[p], ru[p], bi[p], bs[p], bu[p]} = '0;
        end
    end

    logic             rx_flush, rx_open, rx_idle, rx_pending, rx_bad, rx_mc_valid, grant_valid, act_valid, act_prop;
    logic [3:0]       ar_free, aw_free, w_free, r_done, b_done, act_op;
    logic [1:0]       rx_mc_port, rx_mc_b;
    logic [2:0]       rx_mc_r;
    logic [3:0][2:0]  grant_r;
    logic [3:0][1:0]  grant_b;
    logic [3:0][25:0] act_profile;
    logic             tx_enable, tx_forget, misc_valid, misc_ready, mc_valid, mc_ready, tx_owes, tx_busy, flit_valid, flit_ready;
    logic [3:0][8:0]  r_credit;
    logic [3:0][4:0]  b_credit;
    logic [79:0]      misc;
    logic [15:0]      mc;
    logic [7:0]       mc_gap;

    hbf_link_rx #(.RX_AR(RX_AR), .RX_AW(RX_AW), .RX_W(RX_W), .RD_MO(RD_MO)) u_rx (
        .clk, .rst_n, .pl_valid, .pl_data, .pl_flit_cancel, .flush(rx_flush), .open(rx_open),
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arn), .ar_user(aru),
        .aw_valid(awv), .aw_ready(awr), .aw_id(awi), .aw_addr(awa), .aw_len(awn), .aw_user(awu),
        .w_valid(wv), .w_ready(wr), .w_data(wd), .w_last(wl), .r_done, .b_done,
        .ar_free, .aw_free, .w_free, .idle(rx_idle), .pending(rx_pending), .bad(rx_bad),
        .mc_valid(rx_mc_valid), .mc_port(rx_mc_port), .mc_r(rx_mc_r), .mc_b(rx_mc_b),
        .grant_valid, .grant_r, .grant_b, .act_valid, .act_op, .act_prop, .act_profile);

    hbf_link_tx u_tx (
        .clk, .rst_n,
        .r_valid(rv), .r_ready(rr), .r_id(ri), .r_data(rd), .r_resp(rs), .r_last(rl), .r_user(ru),
        .b_valid(bv), .b_ready(br), .b_id(bi), .b_resp(bs), .b_user(bu),
        .enable(tx_enable), .forget(tx_forget), .r_credit, .b_credit, .misc_valid, .misc, .misc_ready,
        .mc_valid, .mc, .mc_ready, .mc_gap, .owes(tx_owes), .busy(tx_busy), .r_done, .b_done,
        .flit_valid, .flit_ready, .flit(lp_data));

    hbf_link_ctl #(.PORTS(PORTS), .RX_AR(RX_AR), .RX_AW(RX_AW), .RX_W(RX_W), .CREDIT_GAP(CREDIT_GAP)) u_ctl (
        .clk, .rst_n, .pl_trdy, .pl_stallreq, .pl_state_sts, .pl_inband_pres, .pl_clk_req, .pl_wake_ack, .pl_rx_active_req,
        .lp_valid, .lp_irdy, .lp_stallack, .lp_state_req, .lp_wake_req, .lp_clk_ack, .lp_rx_active_sts, .lp_linkerror,
        .rx_flush, .rx_open, .ar_free, .aw_free, .w_free, .rx_idle, .rx_pending, .rx_bad, .rx_mc_valid, .rx_mc_port, .rx_mc_r, .rx_mc_b,
        .grant_valid, .grant_r, .grant_b, .act_valid, .act_op, .act_prop, .act_profile,
        .tx_enable, .tx_forget, .r_credit, .b_credit, .misc_valid, .misc, .misc_ready, .mc_valid, .mc, .mc_ready, .mc_gap,
        .tx_owes, .tx_busy, .flit_valid, .flit_ready,
        .link_ready, .link_down, .link_error, .csr_valid, .csr_ready, .csr_write, .csr_addr, .csr_wdata, .csr_rdata);
endmodule
`default_nettype wire
