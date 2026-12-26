// fv1 of the outside review: the FDI above hbf_base_die_fdi when the adapter is cut off at any time. Every input is open, no assumption but the reset.
`default_nettype none
module rev2_fdi (
    input wire       clk, rst_n, adp_on, a_pl_inband_pres, a_pl_clk_req, a_pl_wake_ack, a_pl_rx_active_req, a_pl_stallreq, a_pl_trdy, a_pl_valid, a_pl_flit_cancel,
    input wire       lp_stallack, lp_wake_req, lp_clk_ack, lp_rx_active_sts,
    input wire [3:0] a_pl_state_sts
);
    logic [3:0] pl_state_sts;
    logic       pl_inband_pres, pl_clk_req, pl_wake_ack, pl_rx_active_req, pl_stallreq, pl_trdy, pl_valid, pl_flit_cancel;
    hbf_base_die_fdi u (.*);
    logic seen, was;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);
    logic rx_q, clk_q, wake_q, pres_q, sts_q, ack_q, wreq_q, err_q, off_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {was, rx_q, clk_q, wake_q, pres_q, sts_q, ack_q, wreq_q, err_q, off_q} <= '0;
        else begin
            was   <= 1'b1;
            {rx_q, clk_q, wake_q, pres_q} <= {pl_rx_active_req, pl_clk_req, pl_wake_ack, pl_inband_pres};
            {sts_q, ack_q, wreq_q}        <= {lp_rx_active_sts, lp_clk_ack, lp_wake_req};
            err_q <= pl_state_sts == 4'hA;
            off_q <= !adp_on;
        end
`ifdef OLD_RTL
    // in the old file an adapter that keeps the rules itself: while it is connected it takes nothing back
    always @(posedge clk) if (seen && rst_n && was && adp_on && !off_q)
        r_adapter: assume (!(rx_q && !a_pl_rx_active_req) || sts_q);
`endif
    always @(posedge clk) if (seen && rst_n && was) begin
        a_rx:   assert (!(rx_q && !pl_rx_active_req) || sts_q || err_q);     // the wish for the receiver stands until it is answered
        a_clk:  assert (!(clk_q && !pl_clk_req) || ack_q);                   // so does the wish for the clock
        a_wake: assert (!(wake_q && !pl_wake_ack) || !wreq_q);               // the answer to the wake-up stands as long as the wish
        a_pres: assert (!pres_q || pl_inband_pres);                          // presence is told once and for all
        c_cut:  cover (rx_q && !sts_q && !adp_on && off_q && pl_rx_active_req && !a_pl_rx_active_req);
    end
endmodule
