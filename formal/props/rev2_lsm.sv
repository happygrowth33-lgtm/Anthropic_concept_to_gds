// NEW-LSM-1 of the outside review: a message pulse that stands in the first cycle of S_ERROR. What is it, and does it stop?
// Two link state machines get the same inputs; `b` never sees a fault (run.py cuts b.fault, r_never holds it at E_NONE). All inputs are open.
`default_nettype none
module rev2_lsm_pair import ucie_adapter_pkg::*; #(
    parameter int SB_REPEAT = 3, SB_HOLD = 5, SB_LIMIT = 8
) (
    input wire       clk, rst_n, lp_stallack, lp_wake_req, lp_clk_ack, lp_rx_active_sts, lp_linkerror, r_pl_inband_pres, r_pl_trainerror, r_pl_stallreq,
    input wire       r_pl_clk_req, r_pl_wake_ack, got_cap, cap_fits, got_own, own_num, got_want, got_req, got_rsp, got_wait, got_pm, got_parity,
    input wire       tx_quiet, give_up, progress, rx_idle, heard,
    input wire [3:0] lp_state_req, r_pl_state_sts
);
    localparam logic [3:0] PARAM = 4'd3, ERROR = 4'd10;
    logic [5:0] pa, pb;                                         // cap, req, rsp, wait, no power state, no parity test
    logic       wa, wb;                                         // with cap: "yours are missing"
    ucie_adapter_lsm #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) a (.*,
        .put_cap(pa[0]), .put_req(pa[1]), .put_rsp(pa[2]), .put_wait(pa[3]), .put_pmnak(pa[4]), .put_parnak(pa[5]), .put_want(wa),
        .pl_stallreq(), .pl_state_sts(), .pl_inband_pres(), .pl_clk_req(), .pl_wake_ack(), .pl_rx_active_req(), .r_lp_state_req(), .r_lp_linkerror(),
        .r_lp_stallack(), .r_lp_clk_ack(), .r_lp_wake_req(), .tx_en(), .fdi_open(), .num_in_crc(), .link_up(), .rx_open(), .cause(), .ev_retrain());
    ucie_adapter_lsm #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) b (.*,
        .put_cap(pb[0]), .put_req(pb[1]), .put_rsp(pb[2]), .put_wait(pb[3]), .put_pmnak(pb[4]), .put_parnak(pb[5]), .put_want(wb),
        .pl_stallreq(), .pl_state_sts(), .pl_inband_pres(), .pl_clk_req(), .pl_wake_ack(), .pl_rx_active_req(), .r_lp_state_req(), .r_lp_linkerror(),
        .r_lp_stallack(), .r_lp_clk_ack(), .r_lp_wake_req(), .tx_en(), .fdi_open(), .num_in_crc(), .link_up(), .rx_open(), .cause(), .ev_retrain());

    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        r_never: assume (b.fault == E_NONE);
    end

    logic       err_q;                                          // it was in S_ERROR in the cycle before, too
    logic [3:0] st_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin err_q <= 1'b0; st_q <= '0; end
        else        begin err_q <= a.st == ERROR; st_q <= a.st; end
    wire err   = a.st == ERROR;
    wire first = err && !err_q;

    always @(posedge clk) if (seen && rst_n) begin
        // as long as there was no fault, and in the first cycle of S_ERROR, `a` says just what a machine without the fault says
        a_same:   assert ((err && err_q) || (pa == pb && (!pa[0] || wa == wb)));
        // from the second cycle on it says nothing any more, and it stays there
        a_silent: assert (!(err && err_q) || pa == '0);
        a_stays:  assert (!err_q || err);
        // a partner that alone was reset always gets our capabilities once more together with the end of the link
        a_part:   assert (!(first && a.cause == E_PART && st_q > PARAM) || pa[0]);
        // helping: before the fault the two are the same
        h_same:   assert (err || {a.st, a.cap_in, a.cap_ok, a.cap_no, a.own_in, a.met, a.req_in, a.rsp_in, a.req_out, a.rsp_out, a.ask_train, a.trains, a.pl_wake_ack,
                                  a.pl_rx_active_req, a.rx_open, a.pl_stallreq, a.wait_cnt, a.rep_cnt, a.hold_cnt, a.tx_en, a.r_lp_state_req, a.r_lp_wake_req}
                              == {b.st, b.cap_in, b.cap_ok, b.cap_no, b.own_in, b.met, b.req_in, b.rsp_in, b.req_out, b.rsp_out, b.ask_train, b.trains, b.pl_wake_ack,
                                  b.pl_rx_active_req, b.rx_open, b.pl_stallreq, b.wait_cnt, b.rep_cnt, b.hold_cnt, b.tx_en, b.r_lp_state_req, b.r_lp_wake_req});
        h_rdi:    assert ({a.up, a.up_q, a.pres, a.woke, a.gone, a.away, a.pm_in, a.pm_cnt} == {b.up, b.up_q, b.pres, b.woke, b.gone, b.away, b.pm_in, b.pm_cnt});
        h_out:    assert (err || !(a.st inside {[4'd11:4'd15]}));
        h_error:  assert (!err || !a.rx_open);
        // what the reviewer found: each of the pulses can stand there
        c_cap:    cover (first && pa[0]);
        c_req:    cover (first && pa[1]);
        c_rsp:    cover (first && pa[2]);
        c_wait:   cover (first && pa[3]);
        c_pmnak:  cover (first && pa[4]);
        c_parnak: cover (first && pa[5]);
        c_part:   cover (first && a.cause == E_PART && pa[0]);
        c_two:    cover (first && pa[0] && pa[2]);
    end
endmodule
