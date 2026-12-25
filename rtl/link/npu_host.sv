// npu_host: the compute die's end of one HBF channel's UCIe link, the counterpart of hbf_link_dev.
//
//   flits in  -> npu_host_rx -> R, B              nothing is stored: whoever asked has a place for the answer
//   flits out <- npu_host_tx <- AR, npu_host_wr <- writes in words of 128 bits
//   npu_host_ctl: bring-up, activation, registers (modules of the open core); credits, npu_host_give
//
// It works only with our base die: npu_host_rx knows the fixed places of hbf_link_tx.
`default_nettype none
module npu_host #(
    parameter int RX_R = 960,                   // read data that may be under way per port, granules, 14 per beat
    parameter int RX_B = 44,                    // write responses
    parameter int CREDIT_GAP = 0                // see hbf_link_cfg
) (
    input  wire                 clk,
    input  wire                 rst_n,

    input  wire  [3:0]          ar_valid,
    output logic [3:0]          ar_ready,
    input  wire  [3:0][13:0]    ar_id,
    input  wire  [3:0][35:0]    ar_addr,
    input  wire  [3:0][7:0]     ar_len,
    input  wire  [3:0][8:0]     ar_user,
    output logic [3:0]          r_valid,        // cannot be held up
    output logic [3:0][13:0]    r_id,
    output logic [3:0][511:0]   r_data,
    output logic [3:0][2:0]     r_resp,
    output logic [3:0]          r_last,
    output logic [3:0][8:0]     r_user,
    input  wire  [3:0]          r_free,         // the place of a beat is free again

    input  wire  [3:0]          wr_v,           // see npu_host_wr
    input  wire  [3:0]          wr_a,
    input  wire  [3:0][127:0]   wr_d,
    output logic [3:0]          wr_free_a,
    output logic [3:0]          wr_free_w,
    output logic [3:0]          b_valid,
    output logic [3:0][13:0]    b_id,
    output logic [3:0][2:0]     b_resp,
    output logic [3:0][8:0]     b_user,
    input  wire  [3:0]          b_free,

    // UCIe FDI towards the die-to-die adapter
    input  wire                 pl_valid,
    input  wire  [2047:0]       pl_data,
    input  wire                 pl_flit_cancel,
    input  wire                 pl_trdy,
    input  wire                 pl_stallreq,
    input  wire  [3:0]          pl_state_sts,
    input  wire                 pl_inband_pres,
    input  wire                 pl_clk_req,
    input  wire                 pl_wake_ack,
    input  wire                 pl_rx_active_req,
    output logic                lp_valid,
    output logic                lp_irdy,
    output logic [2047:0]       lp_data,
    output logic                lp_stallack,
    output logic [3:0]          lp_state_req,
    output logic                lp_wake_req,
    output logic                lp_clk_ack,
    output logic                lp_rx_active_sts,
    output logic                lp_linkerror,

    output logic                link_ready,
    output logic                link_down,
    output logic                link_error,
    input  wire                 csr_valid,      // hold until csr_ready
    output logic                csr_ready,
    input  wire                 csr_write,
    input  wire  [15:0]         csr_addr,
    input  wire  [31:0]         csr_wdata,
    output logic [31:0]         csr_rdata
);
    logic [3:0]            arv, arr, awv, awr, wv, wr;
    logic [3:0][66:0]      ar, aw;
    logic [3:0][511:0]     wd;
    logic                  rx_flush, rx_pending, rx_bad, rx_mc_valid, grant_valid, act_valid, act_prop;
    logic [1:0]            rx_mc_port;
    logic [2:0][2:0]       rx_mc_code;
    logic [3:0][2:0][2:0]  grant_code;
    logic [3:0]            act_op;
    logic [3:0][25:0]      act_profile;
    logic                  tx_enable, tx_forget, misc_valid, misc_ready, mc_valid, mc_ready, tx_owes, tx_busy, flit_valid, flit_ready;
    logic [3:0][2:0][8:0]  credit;
    logic [79:0]           misc;
    logic [15:0]           mc;
    logic [7:0]            mc_gap;

    // --------------------------------------------------------- requests on their way, for the end of a session
    logic [3:0][9:0]       n_r, n_w;
    logic [3:0]            none;
    logic                  clean, accept;
    for (genvar p = 0; p < 4; p++) begin : port
        hbf_link_slice #(.W(67)) u_ar (.clk, .rst_n, .i_valid(ar_valid[p]), .i_ready(ar_ready[p]), .i_data({ar_id[p], ar_addr[p], ar_len[p], ar_user[p]}),
            .o_valid(arv[p]), .o_ready(arr[p]), .o_data(ar[p]));
        npu_host_wr u_wr (.clk, .rst_n, .v(wr_v[p]), .a(wr_a[p]), .d(wr_d[p]), .free_a(wr_free_a[p]), .free_w(wr_free_w[p]),
            .aw_valid(awv[p]), .aw_ready(awr[p]), .aw(aw[p]), .w_valid(wv[p]), .w_ready(wr[p]), .w(wd[p]));
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {n_r[p], n_w[p]} <= '0;
            else begin
                n_r[p] <= n_r[p] + 10'(ar_valid[p] && ar_ready[p]) - 10'(r_valid[p] && r_last[p]);
                n_w[p] <= n_w[p] + 10'(wr_v[p] && wr_a[p])         - 10'(b_valid[p]);
            end
        assign none[p] = n_r[p] == '0 && n_w[p] == '0;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {clean, accept} <= '0;
        else begin
            clean  <= &none;
            accept <= |{ar_valid & ar_ready, wr_v & wr_a};      // clean knows of it a cycle later
        end

    npu_host_rx u_rx (
        .clk, .rst_n, .pl_valid, .pl_data, .pl_flit_cancel, .flush(rx_flush),
        .r_valid, .r_id, .r_data, .r_resp, .r_last, .r_user, .b_valid, .b_id, .b_resp, .b_user,
        .pending(rx_pending), .bad(rx_bad), .mc_valid(rx_mc_valid), .mc_port(rx_mc_port), .mc_code(rx_mc_code),
        .grant_valid, .grant_code, .act_valid, .act_op, .act_prop, .act_profile);
    npu_host_tx u_tx (
        .clk, .rst_n, .ar_valid(arv), .ar_ready(arr), .ar, .aw_valid(awv), .aw_ready(awr), .aw, .w_valid(wv), .w_ready(wr), .w(wd),
        .enable(tx_enable), .forget(tx_forget), .credit, .misc_valid, .misc, .misc_ready, .mc_valid, .mc, .mc_ready, .mc_gap,
        .owes(tx_owes), .busy(tx_busy), .flit_valid, .flit_ready, .flit(lp_data));
    npu_host_ctl #(.RX_R(RX_R), .RX_B(RX_B), .CREDIT_GAP(CREDIT_GAP)) u_ctl (
        .clk, .rst_n, .pl_trdy, .pl_stallreq, .pl_state_sts, .pl_inband_pres, .pl_clk_req, .pl_wake_ack, .pl_rx_active_req,
        .lp_valid, .lp_irdy, .lp_stallack, .lp_state_req, .lp_wake_req, .lp_clk_ack, .lp_rx_active_sts, .lp_linkerror,
        .rx_flush, .r_free, .b_free, .rx_pending, .rx_bad, .rx_mc_valid, .rx_mc_port, .rx_mc_code,
        .grant_valid, .grant_code, .act_valid, .act_op, .act_prop, .act_profile,
        .tx_enable, .tx_forget, .credit, .misc_valid, .misc, .misc_ready, .mc_valid, .mc, .mc_ready, .mc_gap,
        .tx_owes, .tx_busy, .clean, .accept, .flit_valid, .flit_ready,
        .link_ready, .link_down, .link_error, .csr_valid, .csr_ready, .csr_write, .csr_addr, .csr_wdata, .csr_rdata);
endmodule
`default_nettype wire
