`timescale 1ns/1ps
`default_nettype none
// Two production adapters per die. All small packets pass through both
// sides of a streaming link, with the logical PHY supplied by rdi_model.
module peer #(parameter bit CHECK = 1) (
    input wire clk, rst_n,
    input wire [1:0] tx_valid, rx_ready,
    output wire [1:0] tx_ready, rx_valid,
    input wire [1:0][633:0] tx_data,
    output wire [1:0][633:0] rx_data,
    input wire [1:0] m_tx_valid, m_rx_ready,
    output wire [1:0] m_tx_ready, m_rx_valid,
    input wire [1:0][2115:0] m_tx_data,
    output wire [1:0][2115:0] m_rx_data,
    output wire [1:0][2:0] m_rx_row
);
    wire [1:0] send, accepted, fault;
    int err_rate;
    initial if (!$value$plusargs("bridge_errors=%d",err_rate)) err_rate = 0;
    wire [31:0] replays [2][2];
    wire [1:0][2047:0] frames;
    wire [1:0][1:0] v, cancel;
    wire [1:0][1:0][2047:0] data;
    for (genvar d=0; d<2; d++) begin : side
        wire m_send, m_accepted;
        wire [2047:0] m_frame;
        bridge u_bridge (
            .m_tx_valid(m_tx_valid[d]), .m_tx_ready(m_tx_ready[d]), .m_tx_data(m_tx_data[d]),
            .m_rx_valid(m_rx_valid[d]), .m_rx_ready(m_rx_ready[d]), .m_rx_data(m_rx_data[d]), .m_rx_row(m_rx_row[d]),
            .m_send, .m_frame, .m_accepted,
            .m_receive(v[d][0]), .m_cancel(cancel[d][0]), .m_incoming(data[d][0]),
            .clk, .rst_n, .tx_valid(tx_valid[d]), .tx_ready(tx_ready[d]), .tx_data(tx_data[d]),
            .rx_valid(rx_valid[d]), .rx_ready(rx_ready[d]), .rx_data(rx_data[d]),
            .send(send[d]), .accepted(accepted[d]), .frame(frames[d]), .receive(v[1-d][1]),
            .cancel(cancel[1-d][1]), .incoming(data[1-d][1]), .fault(fault[d]));
        wire [1:0] trdy, stall, pres, request, ack, active_rx;
        wire [1:0][3:0] state;
        logic [1:0] wake, up, stalled, stallack, rx_ack, clk_ack;
        wire [1:0] run = {state[1]==1,state[0]==1} & ~stalled & ~stallack;
        wire valid = send[d] && run[0];
        wire m_valid = side[1-d].m_send && run[1];
        assign side[1-d].m_accepted = m_valid && trdy[1];
        assign accepted[d] = valid && trdy[0];
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {wake, up, stalled, stallack, rx_ack, clk_ack} <= '0;
            else begin
                wake <= wake | pres;
                up <= up | (wake & ack);
                clk_ack <= request;
                rx_ack <= active_rx;
                stalled <= stall;
                stallack <= stalled & stall;
            end
        d2d_model link (
            .clk, .rst_n, .cfg_lat(8'd8), .cfg_err(err_rate), .cfg_trdy_pm(10'd50), .cfg_skew('0),
            .do_retrain(1'b0), .do_linkerror(1'b0), .lp_valid({m_valid,valid}), .lp_irdy(run),
            .lp_data({side[1-d].m_frame,frames[d]}), .lp_stallack(stallack),
            .lp_state_req({3'd0,up[1],3'd0,up[0]}), .lp_wake_req(wake),
            .lp_clk_ack(clk_ack), .lp_rx_active_sts(rx_ack), .lp_linkerror('0),
            .pl_valid(v[d]), .pl_data(data[d]), .pl_flit_cancel(cancel[d]), .pl_trdy(trdy),
            .pl_stallreq(stall), .pl_state_sts(state), .pl_inband_pres(pres), .pl_clk_req(request),
            .pl_wake_ack(ack), .pl_rx_active_req(active_rx),
            .n_flits(), .n_replays(replays[d]), .active());
        // Compare every packet including payload, source, flags and destination.
        logic [633:0] expected [$];
        always @(posedge clk) if (rst_n) begin
            if (fault[d]) $fatal(1, "bridge credit failure die %0d", d);
            if (CHECK && tx_valid[d] && tx_ready[d]) expected.push_back(tx_data[d] & ~(634'(1) << 603));
            if (CHECK && rx_valid[1-d] && rx_ready[1-d]) begin
                if (expected.size()==0 || expected[0] !== rx_data[1-d]) $fatal(1, "bridge packet mismatch die %0d", d);
                void'(expected.pop_front());
            end
        end
    end
endmodule
`default_nettype wire
