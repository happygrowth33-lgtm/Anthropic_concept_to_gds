// phy_two: the two PHYs of one channel, with a clock of its own for each die.
//
// phy_model (tb/hbf_die) is both PHYs and the wires between them in one clock, here that of the base die's channel. Between it and the compute die
// stands what the PHY there has inside: a buffer in each direction that takes a word in every cycle of one clock and gives one in every cycle of the
// other. Both dies get the same reference clock, so the two clocks have the same frequency and any phase to each other. All signals of the
// interface pass together, so nothing changes its place in time to anything else; only the hand-over of a flit (valid, ready) does
// not bear a way of several cycles, so the flits have places that are counted.
// Side 0 is the compute die, side 1 the base die. A model, not a design.
`default_nettype none
module phy_cross #(
    parameter int W = 8
) (
    input  wire          wclk, rclk,
    input  wire  [W-1:0] d,
    output logic [W-1:0] q,
    output logic [31:0]  slips                  // the buffer ran empty or over: the clocks are not of the same frequency
);
    localparam int N = 8, GAP = 3;
    logic [W-1:0] mem [N];
    int           wp, rp;
    initial begin
        for (int i = 0; i < N; i++) mem[i] = '0;
        q = '0; slips = '0; wp = GAP; rp = 0;
    end
    always @(posedge wclk) begin mem[wp % N] <= d; wp <= wp + 1; end
    always @(posedge rclk) begin
        q <= mem[rp % N];
        if (wp - rp < 2 || wp - rp > N - 2) begin rp <= wp - GAP + 1; slips <= slips + 1; end
        else rp <= rp + 1;
    end
endmodule

module phy_two (
    input  wire  [1:0]         clk,
    input  wire  [1:0]         sb_rst_n, mb_rst_n,
    // see phy_model
    input  wire  [7:0]         cfg_lat,
    input  wire  [9:0]         cfg_trdy_pm,
    input  wire  [31:0]        cfg_err,
    input  wire  [1:0]         bad_go,
    input  wire  [15:0]        cfg_sb_lat,
    input  wire  [31:0]        cfg_sb_lose, cfg_sb_err,
    input  wire                do_retrain, do_linkerror,
    output logic [1:0][31:0]   n_sb, n_flits,
    output logic               active,
    output logic [15:0]        state,
    output logic [31:0]        slips,
    input  wire  [1:0]         lp_valid, lp_irdy,
    input  wire  [1:0][2047:0] lp_data,
    output logic [1:0]         pl_trdy, pl_valid,
    output logic [1:0][2047:0] pl_data,
    output logic [1:0]         pl_error,
    input  wire  [1:0][3:0]    lp_state_req,
    output logic [1:0][3:0]    pl_state_sts,
    output logic [1:0]         pl_inband_pres,
    input  wire  [1:0]         lp_linkerror,
    output logic [1:0]         pl_trainerror, pl_stallreq,
    input  wire  [1:0]         lp_stallack,
    output logic [1:0]         pl_clk_req,
    input  wire  [1:0]         lp_clk_ack, lp_wake_req,
    output logic [1:0]         pl_wake_ack,
    input  wire  [1:0][31:0]   lp_cfg,
    input  wire  [1:0]         lp_cfg_vld,
    output logic [1:0]         pl_cfg_crd,
    output logic [1:0][31:0]   pl_cfg,
    output logic [1:0]         pl_cfg_vld,
    input  wire  [1:0]         lp_cfg_crd
);
    typedef struct packed {
        logic          sb, mb, flit, linkerror, stallack, clk_ack, wake_req, cfg_vld, cfg_crd;
        logic [3:0]    state_req;
        logic [31:0]   cfg;
        logic [2047:0] data;
    } down_t;
    typedef struct packed {
        logic          valid, error, inband, trainerror, stallreq, clk_req, wake_ack, cfg_crd, cfg_vld;
        logic [3:0]    state;
        logic [7:0]    taken;                   // flits that have left the places at the other end, counted
        logic [31:0]   cfg;
        logic [2047:0] data;
    } up_t;
    localparam int PLACES = 16;
    localparam logic [3:0] ST_ACTIVE = 4'h1;
    down_t       a_d, b_d;                      // a_: clock of the compute die, b_: that of the base die
    up_t         b_u, a_u;
    logic [31:0] slip_d, slip_u;
    phy_cross #(.W($bits(down_t))) u_down (.wclk(clk[0]), .rclk(clk[1]), .d(a_d), .q(b_d), .slips(slip_d));
    phy_cross #(.W($bits(up_t)))   u_up   (.wclk(clk[1]), .rclk(clk[0]), .d(b_u), .q(a_u), .slips(slip_u));
    assign slips = slip_d + slip_u;

    // ---- in the clock of the compute die
    logic [7:0] sent;
    initial sent = '0;
    assign pl_trdy[0] = a_u.state == ST_ACTIVE && 8'(sent - a_u.taken) < 8'(PLACES);
    wire   go         = lp_valid[0] && lp_irdy[0] && pl_trdy[0];
    always @(posedge clk[0]) if (go) sent <= sent + 1'b1;
    assign a_d = '{sb: sb_rst_n[0], mb: mb_rst_n[0], flit: go, linkerror: lp_linkerror[0], stallack: lp_stallack[0], clk_ack: lp_clk_ack[0], wake_req: lp_wake_req[0],
                   cfg_vld: lp_cfg_vld[0], cfg_crd: lp_cfg_crd[0], state_req: lp_state_req[0], cfg: lp_cfg[0], data: lp_data[0]};
    assign {pl_valid[0], pl_error[0], pl_inband_pres[0], pl_trainerror[0], pl_stallreq[0], pl_clk_req[0], pl_wake_ack[0], pl_cfg_crd[0], pl_cfg_vld[0],
            pl_state_sts[0], pl_cfg[0], pl_data[0]} = {a_u.valid, a_u.error, a_u.inband, a_u.trainerror, a_u.stallreq, a_u.clk_req, a_u.wake_ack,
                                                       a_u.cfg_crd, a_u.cfg_vld, a_u.state, a_u.cfg, a_u.data};

    // ---- in the clock of the base die: flits wait here for the PHY. What the link gives up when it leaves Active is lost, as in a PHY.
    logic [2047:0] q [2*PLACES];
    logic [7:0]    wr, rd;
    logic          p_trdy, some;
    logic [3:0]    p_state;
    initial {wr, rd} = '0;
    assign some = wr != rd;
    always @(posedge clk[1]) begin
        if (b_d.flit) begin q[wr[$clog2(2*PLACES)-1:0]] <= b_d.data; wr <= wr + 1'b1; end
        if (p_state != ST_ACTIVE) rd <= wr + 8'(b_d.flit);
        else if (some && p_trdy)  rd <= rd + 1'b1;
    end
    assign b_u.taken = rd;
    assign b_u.state = p_state;
    phy_model u_phy (.clk(clk[1]), .sb_rst_n({sb_rst_n[1], b_d.sb}), .mb_rst_n({mb_rst_n[1], b_d.mb}),
        .cfg_lat, .cfg_trdy_pm, .cfg_err, .bad_go, .cfg_sb_lat, .cfg_sb_lose, .cfg_sb_err, .cfg_drop_irq(1'b0), .do_retrain, .do_linkerror,
        .inj_go(1'b0), .inj_d('0), .inj_n('0), .log_n(), .log_i('0), .log_q(), .n_sb, .n_flits, .n_crd(), .active, .state,
        .lp_valid({lp_valid[1], some}), .lp_irdy({lp_irdy[1], some}), .lp_data({lp_data[1], q[rd[$clog2(2*PLACES)-1:0]]}), .pl_trdy({pl_trdy[1], p_trdy}),
        .pl_valid({pl_valid[1], b_u.valid}), .pl_data({pl_data[1], b_u.data}), .pl_error({pl_error[1], b_u.error}),
        .lp_state_req({lp_state_req[1], b_d.state_req}), .pl_state_sts({pl_state_sts[1], p_state}),
        .pl_inband_pres({pl_inband_pres[1], b_u.inband}), .lp_linkerror({lp_linkerror[1], b_d.linkerror}), .pl_trainerror({pl_trainerror[1], b_u.trainerror}),
        .pl_stallreq({pl_stallreq[1], b_u.stallreq}), .lp_stallack({lp_stallack[1], b_d.stallack && !b_d.flit && !some}),
        .pl_clk_req({pl_clk_req[1], b_u.clk_req}), .lp_clk_ack({lp_clk_ack[1], b_d.clk_ack}),
        .lp_wake_req({lp_wake_req[1], b_d.wake_req}), .pl_wake_ack({pl_wake_ack[1], b_u.wake_ack}),
        .lp_cfg({lp_cfg[1], b_d.cfg}), .lp_cfg_vld({lp_cfg_vld[1], b_d.cfg_vld}), .pl_cfg_crd({pl_cfg_crd[1], b_u.cfg_crd}),
        .pl_cfg({pl_cfg[1], b_u.cfg}), .pl_cfg_vld({pl_cfg_vld[1], b_u.cfg_vld}), .lp_cfg_crd({lp_cfg_crd[1], b_d.cfg_crd}));
endmodule
`default_nettype wire
