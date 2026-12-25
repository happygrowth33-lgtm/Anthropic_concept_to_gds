// link_light: small stand-ins for hbf_link_dev and hbf_link_host with the same ports, for tests in which only the die level
// counts: they are translated in seconds and run many times faster than the open link core.
//
// At the FDI they are the real thing: bring-up controller and send interface of the open core are used as they
// are. Above that a flit carries up to three messages, credits for the buffers at the other end, and a running number:
// a flit that gets lost, or a link layer that goes on with a partner that was reset, is reported as link_error.
`default_nettype none
module link_light #(
    parameter int IN    = 12,                           // streams of messages to send
    parameter int OUT   = 8,                            // and to receive
    parameter int DEPTH = 64                            // messages buffered per stream
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  [IN-1:0]           i_valid,
    output logic [IN-1:0]           i_ready,
    input  wire  [IN-1:0][538:0]    i_data,
    output logic [OUT-1:0]          o_valid,
    input  wire  [OUT-1:0]          o_ready,
    output logic [OUT-1:0][538:0]   o_data,
    input  wire                     pl_valid, pl_flit_cancel, pl_trdy, pl_stallreq,
    input  wire  [2047:0]           pl_data,
    input  wire  [3:0]              pl_state_sts,
    input  wire                     pl_inband_pres, pl_clk_req, pl_wake_ack, pl_rx_active_req,
    output logic                    lp_valid, lp_irdy, lp_stallack, lp_wake_req, lp_clk_ack, lp_rx_active_sts, lp_linkerror,
    output logic [2047:0]           lp_data,
    output logic [3:0]              lp_state_req,
    output logic                    link_ready, link_down, link_error
);
    localparam int SLOTS = 3;
    typedef struct packed {logic valid; logic [3:0] to; logic [538:0] d;} msg_t;
    typedef struct packed {logic hello; logic [15:0] num; logic [11:0][3:0] crd; msg_t [SLOTS-1:0] m;} body_t;
    localparam int B_W = $bits(body_t);
    // bits of a flit that belong to the protocol layer: not the header, not the check sums
    function automatic logic [2047:0] pack(input logic [1999:0] b);
        return {16'd0, b[1999:992], 16'd0, b[991:0], 16'd0};
    endfunction
    function automatic logic [1999:0] unpack(input logic [2047:0] f);
        return {f[2031:1024], f[1007:16]};
    endfunction

    logic live, live_q, f_valid, f_ready;
    body_t f, g;
    AOU_FDI_BRINGUP_CTRL u_up (.I_CLK(clk), .I_RESETN(rst_n), .I_PL_STATE_STS(pl_state_sts), .I_PL_INBAND_PRES(pl_inband_pres),
        .I_PL_CLK_REQ(pl_clk_req), .I_PL_WAKE_ACK(pl_wake_ack), .I_PL_RX_ACTIVE_REQ(pl_rx_active_req), .O_LP_STATE_REQ(lp_state_req),
        .O_LP_WAKE_REQ(lp_wake_req), .O_LP_CLK_ACK(lp_clk_ack), .O_LP_RX_ACTIVE_STS(lp_rx_active_sts), .O_LP_LINKERROR(lp_linkerror),
        .O_INT_FSM_IN_ACTIVE(live), .I_AOU_REQ_LINKRESET(1'b0), .I_INT_ACTIVATE_START(1'b0), .I_SW_ACTIVATE_START(1'b1),
        .I_SW_LINKERROR_INJECT(1'b0), .I_SW_RESET(1'b0), .O_FSM_STATE(), .O_LINK_UP());
    logic stall_q;
    always @(posedge clk or negedge rst_n) if (!rst_n) stall_q <= 1'b0; else stall_q <= pl_stallreq;
    AOU_TX_FDI_IF #(.FDI_DATA_WD(2048)) u_tx (.I_CLK(clk), .I_RESETN(rst_n), .I_HW_RESETN(rst_n),
        .I_AOU_TX_FLIT_DATA_VALID(f_valid), .I_AOU_TX_FLIT_DATA(pack(2000'(f))), .O_AOU_TX_FLIT_READY(f_ready),
        .I_FDI_PL_TRDY(pl_trdy), .I_FDI_PL_STALLREQ(stall_q), .I_FDI_PL_STALLREQ_LIVE(pl_stallreq), .I_FDI_PL_STATE_STS(pl_state_sts),
        .O_FDI_LP_DATA(lp_data), .O_FDI_LP_VALID(lp_valid), .O_FDI_LP_IRDY(lp_irdy), .O_FDI_LP_STALLACK(lp_stallack));

    logic [538:0] tq [IN][$];
    logic [538:0] rq [OUT][$];
    int           room [IN];                            // free places at the other end
    int           back [OUT];                           // places to be reported as free
    int           first;
    logic [15:0]  n_tx, n_rx;
    logic         said, heard, v_q;
    logic [1999:0] g_raw;
    assign g = body_t'(g_raw[B_W-1:0]);

    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int i = 0; i < IN; i++)  begin tq[i].delete(); room[i] = DEPTH; end
            for (int i = 0; i < OUT; i++) begin rq[i].delete(); back[i] = 0; end
            first = 0; n_tx = '0; n_rx = '0; said = 1'b0; heard = 1'b0; v_q <= 1'b0; live_q <= 1'b0;
            f_valid <= 1'b0; i_ready <= '0; o_valid <= '0;
            link_ready <= 1'b0; link_down <= 1'b0; link_error <= 1'b0;
        end else begin
            live_q <= live;
            if (live_q && !live) begin link_down <= 1'b1; link_ready <= 1'b0; end
            // ---------------------------------------------- receive; a flit counts if it is not taken back a cycle later
            v_q   <= pl_valid;
            g_raw <= unpack(pl_data);
            if (v_q && !pl_flit_cancel) begin
                if (g.num != n_rx || (g.hello && heard)) link_error <= 1'b1;
                n_rx = n_rx + 1'b1;
                if (g.hello) heard = 1'b1;
                for (int i = 0; i < IN; i++) room[i] += int'(g.crd[i]);
                for (int k = 0; k < SLOTS; k++) if (g.m[k].valid) begin
                    automatic logic [$clog2(OUT)-1:0] to = ($clog2(OUT))'(g.m[k].to);
                    if (int'(g.m[k].to) >= OUT || rq[to].size() >= DEPTH) link_error <= 1'b1;
                    else rq[to].push_back(g.m[k].d);
                end
            end
            // ---------------------------------------------- streams
            for (int i = 0; i < IN; i++) begin
                if (i_valid[i] && i_ready[i]) tq[i].push_back(i_data[i]);
                i_ready[i] <= tq[i].size() < 4 && link_ready;
            end
            for (int i = 0; i < OUT; i++) begin
                if (o_valid[i] && o_ready[i]) begin void'(rq[i].pop_front()); back[i]++; end
                o_valid[i] <= rq[i].size() != 0;
                if (rq[i].size() != 0) o_data[i] <= rq[i][0];
            end
            // ---------------------------------------------- send
            if (f_valid && f_ready) f_valid <= 1'b0;
            if ((!f_valid || f_ready) && live) begin
                automatic body_t b = '0;
                automatic int    k = 0;
                automatic logic  any = !said;
                for (int j = 0; j < IN; j++) begin
                    automatic int i = (first + j) % IN;
                    while (k < SLOTS && tq[i].size() != 0 && room[i] > 0 && link_ready) begin
                        b.m[k] = '{1'b1, 4'(i), tq[i].pop_front()};
                        room[i]--; k++; any = 1'b1;
                    end
                end
                first = (first + 1) % IN;
                for (int i = 0; i < OUT; i++) if (back[i] >= 8 || (back[i] != 0 && any)) any = 1'b1;
                for (int i = 0; i < OUT; i++) if (back[i] != 0) any = 1'b1;
                if (any) begin
                    for (int i = 0; i < OUT; i++) begin
                        automatic int c = back[i] > 15 ? 15 : back[i];
                        b.crd[i] = 4'(c); back[i] -= c;
                    end
                    b.hello = !said; said = 1'b1;
                    b.num   = n_tx;  n_tx = n_tx + 1'b1;
                    f       <= b;
                    f_valid <= 1'b1;
                end
            end
            if (said && heard && live && !link_down) link_ready <= 1'b1;
        end
endmodule

// Same names and ports as in rtl/link. Streams: 0-3 AR, 4-7 AW, 8-11 W to the base die; 0-3 R, 4-7 B back.
module hbf_link_dev #(
    parameter int PORTS = 4, parameter int RX_AR = 44, parameter int RX_AW = 44, parameter int RX_W = 960,
    parameter int RD_MO = 64, parameter int WR_MO = 32, parameter int CREDIT_GAP = 0
) (
    input  wire                      clk, rst_n,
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
    input  wire                      pl_valid,
    input  wire  [2047:0]            pl_data,
    input  wire                      pl_flit_cancel, pl_trdy, pl_stallreq,
    input  wire  [3:0]               pl_state_sts,
    input  wire                      pl_inband_pres, pl_clk_req, pl_wake_ack, pl_rx_active_req,
    output logic                     lp_valid, lp_irdy,
    output logic [2047:0]            lp_data,
    output logic                     lp_stallack,
    output logic [3:0]               lp_state_req,
    output logic                     lp_wake_req, lp_clk_ack, lp_rx_active_sts, lp_linkerror,
    output logic                     link_ready, link_down, link_error,
    input  wire                      csr_valid,
    output logic                     csr_ready,
    input  wire                      csr_write,
    input  wire  [15:0]              csr_addr,
    input  wire  [31:0]              csr_wdata,
    output logic [31:0]              csr_rdata
);
    logic [11:0][538:0] o;
    logic [7:0][538:0]  i;
    assign {csr_ready, csr_rdata} = '0;
    for (genvar p = 0; p < 4; p++) begin : port
        assign i[p]     = 539'({r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]});
        assign i[4 + p] = 539'({b_id[p], b_resp[p], b_user[p]});
        assign {ar_id[p], ar_addr[p], ar_len[p], ar_user[p]} = o[p][66:0];
        assign {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]} = o[4 + p][66:0];
        assign {w_data[p], w_last[p]}                        = o[8 + p][512:0];
    end
    link_light #(.IN(8), .OUT(12)) u (.clk, .rst_n, .i_valid({b_valid, r_valid}), .i_ready({b_ready, r_ready}), .i_data(i),
        .o_valid({w_valid, aw_valid, ar_valid}), .o_ready({w_ready, aw_ready, ar_ready}), .o_data(o),
        .pl_valid, .pl_flit_cancel, .pl_trdy, .pl_stallreq, .pl_data, .pl_state_sts, .pl_inband_pres, .pl_clk_req, .pl_wake_ack,
        .pl_rx_active_req, .lp_valid, .lp_irdy, .lp_stallack, .lp_wake_req, .lp_clk_ack, .lp_rx_active_sts, .lp_linkerror, .lp_data,
        .lp_state_req, .link_ready, .link_down, .link_error);
endmodule

module hbf_link_host #(
    parameter int PORTS = 4, parameter int RX_R = 960, parameter int RX_B = 44, parameter int CREDIT_GAP = 0
) (
    input  wire                      clk, rst_n,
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
    input  wire                      pl_valid,
    input  wire  [2047:0]            pl_data,
    input  wire                      pl_flit_cancel, pl_trdy, pl_stallreq,
    input  wire  [3:0]               pl_state_sts,
    input  wire                      pl_inband_pres, pl_clk_req, pl_wake_ack, pl_rx_active_req,
    output logic                     lp_valid, lp_irdy,
    output logic [2047:0]            lp_data,
    output logic                     lp_stallack,
    output logic [3:0]               lp_state_req,
    output logic                     lp_wake_req, lp_clk_ack, lp_rx_active_sts, lp_linkerror,
    output logic                     link_ready, link_down, link_error,
    input  wire                      csr_valid,
    output logic                     csr_ready,
    input  wire                      csr_write,
    input  wire  [15:0]              csr_addr,
    input  wire  [31:0]              csr_wdata,
    output logic [31:0]              csr_rdata
);
    logic [11:0][538:0] i;
    logic [7:0][538:0]  o;
    assign {csr_ready, csr_rdata} = '0;
    for (genvar p = 0; p < 4; p++) begin : port
        assign i[p]     = 539'({ar_id[p], ar_addr[p], ar_len[p], ar_user[p]});
        assign i[4 + p] = 539'({aw_id[p], aw_addr[p], aw_len[p], aw_user[p]});
        assign i[8 + p] = 539'({w_data[p], w_last[p]});
        assign {r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]} = o[p];
        assign {b_id[p], b_resp[p], b_user[p]}                       = o[4 + p][25:0];
    end
    link_light #(.IN(12), .OUT(8)) u (.clk, .rst_n, .i_valid({w_valid, aw_valid, ar_valid}), .i_ready({w_ready, aw_ready, ar_ready}), .i_data(i),
        .o_valid({b_valid, r_valid}), .o_ready({b_ready, r_ready}), .o_data(o),
        .pl_valid, .pl_flit_cancel, .pl_trdy, .pl_stallreq, .pl_data, .pl_state_sts, .pl_inband_pres, .pl_clk_req, .pl_wake_ack,
        .pl_rx_active_req, .lp_valid, .lp_irdy, .lp_stallack, .lp_wake_req, .lp_clk_ack, .lp_rx_active_sts, .lp_linkerror, .lp_data,
        .lp_state_req, .link_ready, .link_down, .link_error);
endmodule
`default_nettype wire
