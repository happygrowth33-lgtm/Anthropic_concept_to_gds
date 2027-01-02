// host_node: the way to the host, at (MY_X, MY_Y): one UCIe module, the base-die end of the AXI link (hbf_link_dev, one port), host_link and the end of the mesh.
//
//   host chiplet -- PHY -- ucie_adapter -- hbf_link_dev -- AXI4, 512 bits -- host_link -- mesh_end -- second plane
//
// An address of the link has 36 bits; bits 44:36 travel in AxUSER, bits 47:45 are 0. Its beats are whole and have no strobes, so a register is written with one
// beat of 64 bytes: the address names the word of 32 bits that counts, the rest of the beat does nothing.
//
// Start and loss. The module starts by itself. After a LinkError, an error of the link end, or a write to +0x204, the host is cut off from the mesh: writes that
// are not complete end without the words whose beats are missing, answers go nowhere. The adapter, the PHY of this side and the link end stay in reset for HOLD
// cycles, and until nothing of the old link is left; then they start again. The host knows it by the loss on its own side: a write without a B or a read without
// all its beats counts as not done, and it asks again. The mesh and the ports of the memory notice nothing.
`default_nettype none
module host_node import mesh_pkg::*; #(
    parameter int MY_X      = 0,
    parameter int MY_Y      = 7,
    parameter int Y_MID     = Y_MID_DEF,
    parameter int CTL_Y     = Y_MID_DEF,
    parameter int TURN_N    = TURN_N_DEF,
    parameter int TURN_S    = TURN_S_DEF,
    parameter int FAR_N     = 0,
    parameter int FAR_S     = 12,
    parameter int HALF_GB   = 72,
    parameter int DEPTH     = 12,               // link of the mesh, as at its nodes
    parameter int OQ        = 4,
    parameter int RING      = 6,
    parameter int HOLD      = 256,
    parameter int SB_REPEAT = 1_000_000,        // times of the adapter: small in simulations
    parameter int SB_HOLD   = 4_000_000,
    parameter int SB_LIMIT  = 8_000_000,
    localparam int SW       = HDR_SEC + EXTRA_W + 512
) (
    input  wire            clk,
    input  wire            rst_n,               // from anywhere
    input  wire            die,
    // link of the mesh, second plane
    output wire            so_clk, so_v, so_cr,
    output wire  [SW-1:0]  so_d,
    input  wire            si_clk, si_v, si_cr,
    input  wire  [SW-1:0]  si_d,
    input  wire  [2:0]     start,               // see gray_port
    output wire  [7:0]     stat,
    // RDI
    output logic           m_rst_no,            // of the PHY of this side
    output wire            r_lp_valid, r_lp_irdy,
    output wire  [2047:0]  r_lp_data,
    input  wire            r_pl_trdy, r_pl_valid,
    input  wire  [2047:0]  r_pl_data,
    input  wire            r_pl_error,
    output wire  [3:0]     r_lp_state_req,
    input  wire  [3:0]     r_pl_state_sts,
    input  wire            r_pl_stallreq,
    output wire            r_lp_stallack,
    input  wire            r_pl_inband_pres, r_pl_clk_req,
    output wire            r_lp_clk_ack, r_lp_wake_req,
    input  wire            r_pl_wake_ack,
    output wire            r_lp_linkerror,
    input  wire            r_pl_trainerror,
    output wire  [31:0]    r_lp_cfg,
    output wire            r_lp_cfg_vld,
    input  wire            r_pl_cfg_crd,
    input  wire  [31:0]    r_pl_cfg,
    input  wire            r_pl_cfg_vld,
    output wire            r_lp_cfg_crd,
    output wire            link_up,
    output wire            err
);
    localparam logic [3:0] ST_LINKERROR = 4'hA;
    localparam int ERR_CYC = 16;                // so long the adapter may tell the PHY, and the PHY the host
    localparam int HW = $clog2((HOLD > ERR_CYC ? HOLD : ERR_CYC) + 1);
    wire           rn, siv, sir, sov, sor;
    wire  [SW-1:0] sid, sod;
    mesh_end #(.PLANE(PLANE_SEC), .W(SW), .DEPTH(DEPTH), .OQ(OQ), .RING(RING)) u_end (
        .clk, .rst_ni(rst_n), .rst_no(rn), .i_valid(siv), .i_ready(sir), .i_d(sid), .o_valid(sov), .o_ready(sor), .o_d(sod),
        .lo_clk(so_clk), .lo_v(so_v), .lo_cr(so_cr), .lo_d(so_d), .li_clk(si_clk), .li_v(si_v), .li_cr(si_cr), .li_d(si_d), .start, .stat);

    // ------------------------------------------------------------ start and stop of the module
    typedef enum logic [1:0] {S_RST, S_RUN, S_ERR} state_t;
    state_t          st;
    logic [HW-1:0]   cnt;
    logic [7:0]      losses;
    logic            cut, up_q;
    wire             idle, again, link_ready, link_down, link_error;
    wire  [3:0]      f_ps;
    always_ff @(posedge clk or negedge rn)
        if (!rn) begin
            st <= S_RST; cnt <= '0; m_rst_no <= 1'b0; cut <= 1'b1; losses <= '0; up_q <= 1'b0;
        end else begin
            up_q <= link_ready && st == S_RUN;
            case (st)
                S_RST:   if (cnt < HW'(HOLD)) cnt <= cnt + 1'b1;
                         else if (!m_rst_no)  m_rst_no <= idle;
                         else begin cut <= 1'b0; st <= S_RUN; end       // the link end is out of reset and offers nothing yet
                S_RUN:   if (f_ps == ST_LINKERROR || link_error || again) begin
                             st <= S_ERR; cut <= 1'b1; cnt <= '0;
                             if (losses != '1) losses <= losses + 1'b1;
                         end
                default: if (cnt < HW'(ERR_CYC)) cnt <= cnt + 1'b1;     // S_ERR
                         else begin m_rst_no <= 1'b0; cnt <= '0; st <= S_RST; end
            endcase
        end
    assign link_up = up_q;

    // ------------------------------------------------------------ AXI between the link end and host_link; cut apart while the link is in doubt
    wire             awv, awr, wv, wr, wl, bv, br, arv, arr, rv, rr, rl;
    wire             awv_l, wv_l, arv_l, br_l, rr_l;                    // as the link end drives them
    wire  [13:0]     awi, ari, bi, ri;
    wire  [35:0]     awa, ara;
    wire  [7:0]      awn, arn;
    wire  [8:0]      awu, aru;
    wire  [511:0]    wd, rd;
    wire  [1:0]      bs, rs;
    assign {awv, wv, arv} = {awv_l, wv_l, arv_l} & {3{!cut}};
    assign {br, rr}       = {br_l, rr_l} | {2{cut}};
    host_link #(.MY_X(MY_X), .MY_Y(MY_Y), .Y_MID(Y_MID), .CTL_Y(CTL_Y), .TURN_N(TURN_N), .TURN_S(TURN_S), .FAR_N(FAR_N), .FAR_S(FAR_S), .HALF_GB(HALF_GB), .IDW(14), .REG_SIZE(6)) u_host (
        .clk, .rst_n(rn), .die,
        .aw_valid(awv), .aw_ready(awr), .aw_id(awi), .aw_addr({3'd0, awu, awa}), .aw_len(awn), .aw_size(3'd6), .aw_burst(2'b01),
        .w_valid(wv), .w_ready(wr), .w_data(wd), .w_strb('1), .w_last(wl), .b_valid(bv), .b_ready(br), .b_id(bi), .b_resp(bs),
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr({3'd0, aru, ara}), .ar_len(arn), .ar_size(3'd6), .ar_burst(2'b01),
        .r_valid(rv), .r_ready(rr), .r_id(ri), .r_data(rd), .r_resp(rs), .r_last(rl),
        .si_valid(siv), .si_ready(sir), .si_d(sid), .so_valid(sov), .so_d(sod), .so_ready(sor), .err,
        .cut, .idle, .link({16'd0, losses, 3'd0, cut, st, link_down, up_q}), .again);

    // ------------------------------------------------------------ link end and adapter
    wire             f_lv, f_li, f_pt, f_pv, f_pc, f_sr, f_sa, f_ip, f_cq, f_ca, f_wq, f_wa, f_rr, f_rs, f_le;
    wire  [2047:0]   f_ld, f_pd;
    wire  [3:0]      f_ls;
    hbf_link_dev #(.PORTS(1), .RX_W(320)) u_dev (
        .clk, .rst_n(m_rst_no),
        .ar_valid(arv_l), .ar_ready(arr && !cut), .ar_id(ari), .ar_addr(ara), .ar_len(arn), .ar_user(aru),
        .r_valid(rv && !cut), .r_ready(rr_l), .r_id(ri), .r_data(rd), .r_resp({1'b0, rs}), .r_last(rl), .r_user('0),
        .aw_valid(awv_l), .aw_ready(awr && !cut), .aw_id(awi), .aw_addr(awa), .aw_len(awn), .aw_user(awu),
        .w_valid(wv_l), .w_ready(wr && !cut), .w_data(wd), .w_last(wl), .b_valid(bv && !cut), .b_ready(br_l), .b_id(bi), .b_resp({1'b0, bs}), .b_user('0),
        .pl_valid(f_pv), .pl_data(f_pd), .pl_flit_cancel(f_pc), .pl_trdy(f_pt), .pl_stallreq(f_sr), .pl_state_sts(f_ps), .pl_inband_pres(f_ip), .pl_clk_req(f_cq),
        .pl_wake_ack(f_wa), .pl_rx_active_req(f_rr), .lp_valid(f_lv), .lp_irdy(f_li), .lp_data(f_ld), .lp_stallack(f_sa), .lp_state_req(f_ls), .lp_wake_req(f_wq),
        .lp_clk_ack(f_ca), .lp_rx_active_sts(f_rs), .lp_linkerror(f_le),
        .link_ready, .link_down, .link_error, .csr_valid(1'b0), .csr_ready(), .csr_write(1'b0), .csr_addr('0), .csr_wdata('0), .csr_rdata());
    ucie_adapter_wrap #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u_adp (
        .clk, .rst_n(m_rst_no),
        .lp_valid(f_lv), .lp_irdy(f_li), .lp_data(f_ld), .pl_trdy(f_pt), .pl_valid(f_pv), .pl_data(f_pd), .pl_flit_cancel(f_pc), .lp_state_req(f_ls), .pl_state_sts(f_ps),
        .pl_stallreq(f_sr), .lp_stallack(f_sa), .pl_inband_pres(f_ip), .pl_clk_req(f_cq), .lp_clk_ack(f_ca), .lp_wake_req(f_wq), .pl_wake_ack(f_wa), .pl_rx_active_req(f_rr),
        .lp_rx_active_sts(f_rs), .lp_linkerror(f_le),
        .r_lp_valid, .r_lp_irdy, .r_lp_data, .r_pl_trdy, .r_pl_valid, .r_pl_data, .r_pl_error, .r_lp_state_req, .r_pl_state_sts, .r_pl_stallreq, .r_lp_stallack,
        .r_pl_inband_pres, .r_pl_clk_req, .r_lp_clk_ack, .r_lp_wake_req, .r_pl_wake_ack, .r_lp_linkerror, .r_pl_trainerror, .r_lp_cfg, .r_lp_cfg_vld, .r_pl_cfg_crd,
        .r_pl_cfg, .r_pl_cfg_vld, .r_lp_cfg_crd,
        .err_cause(), .num_mode(), .n_tx_flits(), .n_rx_flits(), .n_replays(), .n_repeated(), .n_nops(), .n_crc_err(), .n_seq_err(), .n_idle(), .n_retrains(), .n_sb_err());
endmodule
`default_nettype wire
