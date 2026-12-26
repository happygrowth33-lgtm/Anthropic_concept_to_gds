// fv13 of the outside review, finding 3.3 and NEW-ADP-1: an answer from before a Retrain must not count behind it. All inputs are open, except for the
// rule for the PHY: an old message comes to its end before the RDI is Active again.
`default_nettype none
module rev2_old import ucie_adapter_pkg::*; #(
    parameter int SB_REPEAT = 3, SB_HOLD = 5, SB_LIMIT = 8
) (
    input wire       clk, rst_n, lp_stallack, lp_wake_req, lp_clk_ack, lp_rx_active_sts, lp_linkerror, r_pl_inband_pres, r_pl_trainerror, r_pl_stallreq,
    input wire       r_pl_clk_req, r_pl_wake_ack, got_cap, cap_fits, got_own, own_num, got_want, got_req, got_rsp, got_wait, got_pm, got_parity,
    input wire       tx_quiet, give_up, progress, rx_idle, heard, got_num, num_ok,
    input wire [3:0] lp_state_req, r_pl_state_sts,
    input wire       old                                        // with got_rsp: sent before the RDI left Active
);
    localparam logic [3:0] SHAKE = 4'd5, ACTIVE = 4'd6;
    logic pl_rx_active_req, tx_en, rx_open, link_up;
    logic [3:0] pl_state_sts;
    ucie_adapter_lsm #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u (.*,
        .put_cap(), .put_req(), .put_rsp(), .put_wait(), .put_want(),
`ifndef OLD_RTL
        .put_pmnak(), .put_parnak(),
`endif
        .pl_stallreq(), .pl_inband_pres(), .pl_clk_req(), .pl_wake_ack(), .r_lp_state_req(), .r_lp_linkerror(),
        .r_lp_stallack(), .r_lp_clk_ack(), .r_lp_wake_req(), .fdi_open(), .num_in_crc(), .cause(), .ev_retrain());
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    logic fresh, trained, late;                                 // an answer from after the last return of the RDI has come; there was a Retrain; an old one came in it
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {fresh, trained, late} <= '0;
        else begin
            fresh   <= u.up && (fresh || (got_rsp && !old));
            if (u.st == ACTIVE && !u.up) trained <= 1'b1;
            if (trained && !u.up && got_rsp && old) late <= 1'b1;
        end
    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        if (seen && rst_n) begin
            r_rule1: assume (!(got_rsp && old && u.up));        // the rule for the PHY
            r_new:   assume (!(got_rsp && !old && !u.up));      // what comes while the RDI is down was sent before
        end
    end
    logic open_q;
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) open_q <= 1'b0; else open_q <= u.st == ACTIVE;
    always @(posedge clk) if (seen && rst_n) begin
        a_new:   assert (!u.rsp_in || fresh || !u.up);          // no answer from before counts once the RDI is up
        a_open:  assert (!(u.st == ACTIVE && !open_q) || fresh || $past(heard));  // Active again only with a new answer, or a flit that has come
        a_again: assert (!(trained && u.st == ACTIVE && !open_q) || fresh || $past(heard));      // the same after a Retrain
        c_late:  cover (late && u.st == ACTIVE && u.up && fresh);                 // an old answer came in the Retrain, and the link opened again properly
    end
endmodule
