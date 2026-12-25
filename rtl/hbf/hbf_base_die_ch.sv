// hbf_base_die_ch: everything behind one UCIe module: adapter, AXI over UCIe, sideband registers, flash channel. Only here
// two clocks meet, the reference clock and the clock of the RDI, and only in modules called hbf_sync*.
//
//             reset domain  adp                link                 ch               sb (sideband, always-on supply)
//   RDI main band <-> ucie_adapter_wrap <-> hbf_link_dev <-> hbf_channel <-> core dies
//   RDI sideband  <----------- adapter's messages, register packets, interrupt ----------------> hbf_sbreg
//
// hbf_rst says when a part is cut off (*_on) and when it is reset. What a part says to one that may live longer passes
// an hbf_sync_iso with the *_on of the speaker, apart from data that count only together with a valid that does.
//
// Codes of the link events for hbf_log (kind EV_LINK): 1 link up, 2 retrain, 3 link error: PHY, 4 asked for by the
// protocol layer (also shutdown), 5 partner cannot do what we need, 6 no answer over the sideband, 7 repeats did not
// help, 8 error inside the AXI-over-UCIe layer, 9 sideband packet damaged, 10 BUCR type 00 was carried out, 11 type 01,
// 12 link error: the other die has reset its adapter alone.
`default_nettype none
// In the layout adapter and link are macros of one size and know no parameters.
`ifdef SYNTHESIS
`define SIZE(p)
`else
`define SIZE(p) #p
`endif
module hbf_base_die_ch
    import hbf_mgt_pkg::*;
#(
    parameter int PL_LG      = 7,
    parameter int BLK_LG     = 10,
    parameter int LB_W       = 6,
    parameter int SPARES     = 4,
    parameter int STAGES     = 4,               // registers on the way to the core dies and back
    parameter int RD_MO      = 64,              // read bursts per port that the link hands on without an answer
    parameter int WR_MO      = 128,             // write bursts; 64 single writes of one 4 KiB unit are answered together, so
                                                // less than 64 would never end
    parameter int RX_AR      = 44,              // receive buffers of the link per port: read and write requests. 16 are enough
    parameter int RX_AW      = 44,              // for pages, but slow down reads of 64 bytes, and in memories they save nothing;
    parameter int RX_W       = 168,             // write data in pieces of 5 bytes, 14 per beat. One port gets RX_W / 14 beats
                                                // per round trip of a credit: 14 GB/s need up to 54 cycles for it
    parameter int IRQ_REPEAT = 65_536,          // hbf_sbreg
    parameter int CSR_LIMIT  = 65_536,
    parameter int SB_REPEAT  = 1_000_000,       // ucie_adapter_wrap, cycles
    parameter int SB_HOLD    = 4_000_000,
    parameter int SB_LIMIT   = 8_000_000
) (
    input  wire                             refclk,
    input  wire                             lclk,               // from the PHY; runs as soon as its sideband is alive
    // hbf_rst, in refclk
    input  wire                             aon_rst_n,
    input  wire                             sb_rst_n,
    input  wire                             adp_on,
    input  wire                             link_on,
    input  wire                             ch_on,
    input  wire                             adp_rst_n,
    input  wire                             link_rst_n,
    input  wire                             ch_rst_n,
    output logic                            rq_valid,
    output logic [1:0]                      rq_type,
    output logic                            quiet,
    output logic [2:0]                      part_rst_n,         // {ch, link, adp}: the resets as the parts have them
    // hbf_aon, in refclk
    output logic                            aq_valid,
    output logic                            aq_we,
    output logic [11:0]                     aq_addr,
    output logic [31:0]                     aq_wdata,
    input  wire                             aq_ack,
    input  wire  [31:0]                     aq_rdata,
    input  wire                             cold,
    input  wire                             lived,
    output logic                            run,
    output logic                            fatal,
    output logic                            stopped,
    output logic                            tables_ok,
    output logic                            awake,
    output logic                            cattrip,
    output logic                            light,
    output logic                            shutdown,
    input  wire  [7:0]                      tj,                 // hottest sensor of the stack, 0.5 C per step

    // RDI, in lclk
    output logic                            r_lp_valid,
    output logic                            r_lp_irdy,
    output logic [2047:0]                   r_lp_data,
    input  wire                             r_pl_trdy,
    input  wire                             r_pl_valid,
    input  wire  [2047:0]                   r_pl_data,
    input  wire                             r_pl_error,
    output logic [3:0]                      r_lp_state_req,
    input  wire  [3:0]                      r_pl_state_sts,
    input  wire                             r_pl_stallreq,
    output logic                            r_lp_stallack,
    input  wire                             r_pl_inband_pres,
    input  wire                             r_pl_clk_req,
    output logic                            r_lp_clk_ack,
    output logic                            r_lp_wake_req,
    input  wire                             r_pl_wake_ack,
    output logic                            r_lp_linkerror,
    input  wire                             r_pl_trainerror,
    output logic [31:0]                     r_lp_cfg,
    output logic                            r_lp_cfg_vld,
    input  wire                             r_pl_cfg_crd,
    input  wire  [31:0]                     r_pl_cfg,
    input  wire                             r_pl_cfg_vld,
    output logic                            r_lp_cfg_crd,

    // core dies of this channel, in lclk (3.1 of the plan)
    output logic [1:0]                      nc_valid,
    input  wire  [1:0]                      nc_ready,
    output logic [1:0][2:0]                 nc_op,
    output logic [1:0][PL_LG-1:0]           nc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     nc_row,
    output logic [1:0][2:0]                 nc_lvl,
    input  wire  [1:0]                      nr_ready,
    input  wire  [(1<<PL_LG)-1:0]           np_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    input  wire  [(1<<PL_LG)-1:0]           np_fail,
    output logic [1:0]                      nd_valid,
    output logic [1:0][PL_LG-1:0]           nd_plane,
    output logic [1:0][4:0]                 nd_beat,
    output logic [1:0]                      nd_free,
    input  wire  [1:0]                      nq_valid,
    input  wire  [1:0][1151:0]              nq_data,
    output logic [1:0]                      ni_valid,
    output logic [1:0][PL_LG-1:0]           ni_plane,
    output logic [1:0][4:0]                 ni_beat,
    output logic [1:0][1151:0]              ni_data,
    output logic [1:0]                      pins_clk,           // lclk as the registers here have it, and their reset: for the
    output logic [1:0]                      pins_rst_n          // registers on the way to each core-die channel (hbf_die_chain)
);
    localparam int PORTS = 4;

    // ------------------------------------------------------------ resets and connections, in lclk
    logic rst_sb_n, rst_chan_n, rst_ch_n, rst_link_n, rst_adp_n;
    logic l_adp, l_link, l_ch;                          // *_on
    hbf_sync_rst u_rst_sb   (.clk(lclk), .arst_n(sb_rst_n), .srst_n(1'b1),       .rst_n(rst_sb_n));
    hbf_sync_rst u_rst_ch   (.clk(lclk), .arst_n(sb_rst_n), .srst_n(ch_rst_n),   .rst_n(rst_chan_n));
    hbf_rst_way  u_rst_way  (.clk(lclk), .rst_n(rst_chan_n), .q(rst_ch_n));     // as in hbf_channel, for what belongs to it in here
    hbf_sync_rst u_rst_link (.clk(lclk), .arst_n(sb_rst_n), .srst_n(link_rst_n), .rst_n(rst_link_n));
    hbf_sync_rst u_rst_adp  (.clk(lclk), .arst_n(sb_rst_n), .srst_n(adp_rst_n),  .rst_n(rst_adp_n));
    hbf_sync #(.W(3)) u_part (.clk(refclk), .rst_n(aon_rst_n), .d({rst_ch_n, rst_link_n, rst_adp_n}), .q(part_rst_n));
    // The `on` of a part has the reset of the same part. In operation it is low long before that one begins and rises long
    // after it. If the PHY stops the clock in between, it is still never high while the part is in reset.
    hbf_sync u_on_ch   (.clk(lclk), .rst_n(rst_ch_n),   .d(ch_on),   .q(l_ch));
    hbf_sync u_on_link (.clk(lclk), .rst_n(rst_link_n), .d(link_on), .q(l_link));
    hbf_sync u_on_adp  (.clk(lclk), .rst_n(rst_adp_n),  .d(adp_on),  .q(l_adp));

    // ------------------------------------------------------------ adapter
    logic [3:0]    f_state, f_state_req, err_cause;
    logic          f_inband, f_clk_req, f_wake_ack, f_rx_req, f_stallreq, f_trdy, f_valid, f_cancel;
    logic          l_valid, l_irdy, l_stallack, l_clk_ack, l_wake_req, l_rx_sts, l_linkerror, num_mode;
    logic [2047:0] f_data, l_data;
    logic [31:0]   a_lp_cfg, a_pl_cfg;
    logic          a_lp_cfg_vld, a_pl_cfg_crd, a_pl_cfg_vld, a_lp_cfg_crd;
    localparam int CNT_W = 32;                          // counters for software, which takes differences
    logic [CNT_W-1:0] n_tx, n_rx, n_replays, n_crc, n_seq, n_train, n_sb;
    logic          c_shutdown, i_shutdown;              // of the channel; the second one behind its gate
    logic [7:0]    k_level;                             // levels of the channel behind gate and register; [0] is the shutdown
    assign err_cause[3] = 1'b0;
    ucie_adapter_wrap `SIZE((.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT), .CNT_W(CNT_W))) u_adapter (
        .clk(lclk), .rst_n(rst_adp_n),
        .lp_valid(l_valid), .lp_irdy(l_irdy), .lp_data(l_data), .pl_trdy(f_trdy), .pl_valid(f_valid), .pl_data(f_data),
        .pl_flit_cancel(f_cancel), .lp_state_req(f_state_req), .pl_state_sts(f_state), .pl_stallreq(f_stallreq),
        .lp_stallack(l_stallack), .pl_inband_pres(f_inband), .pl_clk_req(f_clk_req), .lp_clk_ack(l_clk_ack),
        .lp_wake_req(l_wake_req), .pl_wake_ack(f_wake_ack), .pl_rx_active_req(f_rx_req), .lp_rx_active_sts(l_rx_sts),
        .lp_linkerror(l_linkerror || k_level[0]),       // 9.2: at shutdown the host sees a link error
        .r_lp_valid, .r_lp_irdy, .r_lp_data, .r_pl_trdy, .r_pl_valid, .r_pl_data, .r_pl_error,
        .r_lp_state_req, .r_pl_state_sts, .r_pl_stallreq, .r_lp_stallack, .r_pl_inband_pres, .r_pl_clk_req,
        .r_lp_clk_ack, .r_lp_wake_req, .r_pl_wake_ack, .r_lp_linkerror, .r_pl_trainerror,
        .r_lp_cfg(a_lp_cfg), .r_lp_cfg_vld(a_lp_cfg_vld), .r_pl_cfg_crd(a_pl_cfg_crd),
        .r_pl_cfg(a_pl_cfg), .r_pl_cfg_vld(a_pl_cfg_vld), .r_lp_cfg_crd(a_lp_cfg_crd),
        .err_cause(err_cause[2:0]), .num_mode, .n_tx_flits(n_tx), .n_rx_flits(n_rx), .n_replays(n_replays), .n_repeated(), .n_nops(),
        .n_crc_err(n_crc), .n_seq_err(n_seq), .n_idle(), .n_retrains(n_train), .n_sb_err(n_sb));

    // ------------------------------------------------------------ AXI over UCIe
    logic [3:0]    p_state;
    logic          p_inband, p_clk_req, p_wake_ack, p_rx_req, p_stallreq, p_trdy, p_valid, p_cancel;
    logic          link_ready, link_down, link_error;
    logic [PORTS-1:0]        l_ar_valid, l_ar_ready, l_r_valid, l_r_ready, l_aw_valid, l_aw_ready, l_w_valid, l_w_ready, l_b_valid, l_b_ready;
    logic [PORTS-1:0]        ar_valid, ar_ready, r_valid, r_ready, r_last, aw_valid, aw_ready, w_valid, w_ready, w_last, b_valid, b_ready;
    logic [PORTS-1:0][13:0]  ar_id, r_id, aw_id, b_id;
    logic [PORTS-1:0][35:0]  ar_addr, aw_addr;
    logic [PORTS-1:0][7:0]   ar_len, aw_len;
    logic [PORTS-1:0][8:0]   ar_user, r_user, aw_user, b_user;
    logic [PORTS-1:0][2:0]   r_resp, b_resp;
    logic [PORTS-1:0][511:0] r_data, w_data;

    hbf_base_die_fdi u_fdi (.clk(lclk), .rst_n(rst_link_n), .adp_on(l_adp),
        .a_pl_state_sts(f_state), .a_pl_inband_pres(f_inband), .a_pl_clk_req(f_clk_req), .a_pl_wake_ack(f_wake_ack),
        .a_pl_rx_active_req(f_rx_req), .a_pl_stallreq(f_stallreq), .a_pl_trdy(f_trdy), .a_pl_valid(f_valid), .a_pl_flit_cancel(f_cancel),
        .pl_state_sts(p_state), .pl_inband_pres(p_inband), .pl_clk_req(p_clk_req), .pl_wake_ack(p_wake_ack),
        .pl_rx_active_req(p_rx_req), .pl_stallreq(p_stallreq), .pl_trdy(p_trdy), .pl_valid(p_valid), .pl_flit_cancel(p_cancel),
        .lp_stallack(l_stallack), .lp_wake_req(l_wake_req), .lp_clk_ack(l_clk_ack), .lp_rx_active_sts(l_rx_sts));

    hbf_link_dev `SIZE((.PORTS(PORTS), .RX_AR(RX_AR), .RX_AW(RX_AW), .RX_W(RX_W), .RD_MO(RD_MO), .WR_MO(WR_MO))) u_link (.clk(lclk), .rst_n(rst_link_n),
        .ar_valid(l_ar_valid), .ar_ready(l_ar_ready), .ar_id, .ar_addr, .ar_len, .ar_user,
        .r_valid(l_r_valid), .r_ready(l_r_ready), .r_id, .r_data, .r_resp, .r_last, .r_user,
        .aw_valid(l_aw_valid), .aw_ready(l_aw_ready), .aw_id, .aw_addr, .aw_len, .aw_user,
        .w_valid(l_w_valid), .w_ready(l_w_ready), .w_data, .w_last,
        .b_valid(l_b_valid), .b_ready(l_b_ready), .b_id, .b_resp, .b_user,
        .pl_valid(p_valid), .pl_data(f_data), .pl_flit_cancel(p_cancel), .pl_trdy(p_trdy), .pl_stallreq(p_stallreq),
        .pl_state_sts(p_state), .pl_inband_pres(p_inband), .pl_clk_req(p_clk_req), .pl_wake_ack(p_wake_ack),
        .pl_rx_active_req(p_rx_req), .lp_valid(l_valid), .lp_irdy(l_irdy), .lp_data(l_data), .lp_stallack(l_stallack),
        .lp_state_req(f_state_req), .lp_wake_req(l_wake_req), .lp_clk_ack(l_clk_ack), .lp_rx_active_sts(l_rx_sts),
        .lp_linkerror(l_linkerror), .link_ready, .link_down, .link_error,
        .csr_valid(1'b0), .csr_ready(), .csr_write(1'b0), .csr_addr('0), .csr_wdata('0), .csr_rdata());

    // ------------------------------------------------------------ between link and channel
    // Shut while the link is cut off or lost (BUCR 01, LinkError, shutdown). hbf_route then throws away the answers to
    // the commands that are still under way: nobody waits for them, and the next session uses the same IDs again.
    typedef enum logic [2:0] {G_SHUT, G_OPEN, G_FLUSH, G_WAIT, G_DRAIN} gate_t;
    gate_t  gate;
    logic   flush, flushing, k_ready, k_down, k_error;
    assign flush = gate == G_FLUSH;
    hbf_sync_iso #(.W(3)) u_iso_state (.on(l_link), .d({link_ready, link_down, link_error}), .q({k_ready, k_down, k_error}));
    always_ff @(posedge lclk or negedge rst_ch_n)
        if (!rst_ch_n) gate <= G_SHUT;
        else case (gate)
            G_SHUT:  if (k_ready && !k_down) gate <= G_OPEN;
            G_OPEN:  if (!l_link || k_down)  gate <= G_FLUSH;
            G_FLUSH: gate <= G_WAIT;
            G_WAIT:  if (flushing) gate <= G_DRAIN;     // it follows some cycles later (registers at the pins of hbf_route)
            default: if (!flushing) gate <= G_SHUT;
        endcase
    // gate == G_OPEN, once more as a register at the pins of every port, [0] for reads and [1] for writes: the gap between link and route is
    // 0.63 mm long, and with the way of one register to all the ports nothing of the cycle would be left
    logic [1:0][PORTS-1:0] open;
    logic                  open_d;
    assign open_d = !k_down && (gate == G_SHUT ? k_ready : gate == G_OPEN && l_link);
    for (genvar p = 0; p < PORTS; p++) begin : g_port
        for (genvar i = 0; i < 2; i++) begin : g_copy
            hbf_way_open u_open (.clk(lclk), .rst_n(rst_ch_n), .d(open_d), .q(open[i][p]));
        end
        hbf_sync_iso #(.W(2)) u_iso_rd (.on(open[0][p]), .d({l_ar_valid[p], l_r_ready[p]}), .q({ar_valid[p], r_ready[p]}));
        hbf_sync_iso #(.W(3)) u_iso_wr (.on(open[1][p]), .d({l_aw_valid[p], l_w_valid[p], l_b_ready[p]}), .q({aw_valid[p], w_valid[p], b_ready[p]}));
        assign {l_ar_ready[p], l_r_valid[p]}                = {ar_ready[p], r_valid[p]} & {2{open[0][p]}};
        assign {l_aw_ready[p], l_w_ready[p], l_b_valid[p]}  = {aw_ready[p], w_ready[p], b_valid[p]} & {3{open[1][p]}};
    end

    // ------------------------------------------------------------ flash channel
    logic             c_irq, ao_valid, ao_ack, ao_we, sb_valid, sb_ack, sb_we, sb_mmio, sb_err;
    logic [11:0]      ao_addr;
    logic [31:0]      ao_wdata, ao_rdata, sb_wdata, sb_rdata;
    logic [19:0]      sb_addr;
    logic             c_rst_req, c_run, c_fatal, c_tables, c_cattrip, c_light, c_cold, c_lived;
    logic [1:0]       c_rst_type, c_shst;
    logic [7:0]       c_tj;
    logic             lk_event_valid;
    logic [3:0]       lk_event_code;
    logic [7:0][31:0] lk_stat;
    hbf_channel #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(STAGES)) u_channel (
        .clk(lclk), .rst_n(rst_chan_n), .cold(c_cold), .first(!c_lived),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_resp, .r_last, .r_user,
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid, .w_ready, .w_data, .w_last,
        .b_valid, .b_ready, .b_id, .b_resp, .b_user, .flush, .flushing,
        .irq(c_irq), .ao_valid, .ao_ack, .ao_we, .ao_addr, .ao_wdata, .ao_rdata,
        .sb_valid, .sb_ack, .sb_we, .sb_mmio, .sb_addr, .sb_wdata, .sb_rdata, .sb_err,
        .rst_req(c_rst_req), .rst_type(c_rst_type), .tj(c_tj), .cattrip(c_cattrip), .light(c_light), .shutdown(c_shutdown),
        .run(c_run), .fatal(c_fatal), .shst(c_shst), .tables_ok(c_tables), .lk_event_valid, .lk_event_code, .lk_stat,
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .nr_ready, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data, .pins_clk, .pins_rst_n);

    // ------------------------------------------------------------ registers and interrupt over the sideband
    logic        s_valid, s_done, s_we, ev_bad;
    logic [11:0] s_addr;
    logic [31:0] s_wdata, s_rdata;
    hbf_sbreg #(.IRQ_REPEAT(IRQ_REPEAT), .CSR_LIMIT(CSR_LIMIT)) u_sbreg (.clk(lclk), .rst_n(rst_sb_n), .adp_on(l_adp), .ch_on(l_ch),
        .a_lp_cfg, .a_lp_cfg_vld, .a_pl_cfg_crd, .a_pl_cfg, .a_pl_cfg_vld, .a_lp_cfg_crd,
        .r_lp_cfg, .r_lp_cfg_vld, .r_pl_cfg_crd, .r_pl_cfg, .r_pl_cfg_vld, .r_lp_cfg_crd,
        .sb_valid, .sb_ack, .sb_we, .sb_mmio, .sb_addr, .sb_wdata, .sb_rdata, .sb_err,
        .ao_valid, .ao_ack, .ao_we, .ao_addr, .ao_wdata, .ao_rdata,
        .aq_valid(s_valid), .aq_ack(s_done), .aq_we(s_we), .aq_addr(s_addr), .aq_wdata(s_wdata), .aq_rdata(s_rdata),
        .irq(c_irq), .lk_stat, .ev_bad);
    hbf_sync_req #(.QW(1 + 12 + 32), .AW(32)) u_aq (
        .s_clk(lclk), .s_rst_n(rst_sb_n), .s_valid(s_valid), .s_q({s_we, s_addr, s_wdata}), .s_done(s_done), .s_a(s_rdata),
        .d_clk(refclk), .d_rst_n(aon_rst_n), .d_valid(aq_valid), .d_q({aq_we, aq_addr, aq_wdata}), .d_ack(aq_ack), .d_a(aq_rdata));

    // ------------------------------------------------------------ to and from the reference clock
    // Each level gets a register behind its gate, so nothing but registers crosses.
    localparam int CLEAR_LG = 7;                        // 2**CLEAR_LG cycles: hbf_csr and hbf_therm need one to clear what `first`
    logic [CLEAR_LG:0] age;                             // tells them to, hbf_log 64 for its memory; the ways of `first` and of the resets in hbf_channel take 10
    logic       i_req, k_req, i_shut, k_quiet, i_run, i_fatal, i_stop, i_tables, i_awake, i_cattrip, i_light;
    logic [1:0] i_type, k_type;
    hbf_sync_iso #(.W(12)) u_iso_ch (.on(l_ch),
        .d({gate == G_SHUT, c_rst_req, c_rst_type, c_run, c_fatal, c_shst == 2'd2, c_tables, age[CLEAR_LG], c_cattrip, c_light, c_shutdown}),
        .q({i_shut, i_req, i_type, i_run, i_fatal, i_stop, i_tables, i_awake, i_cattrip, i_light, i_shutdown}));
    // They fall with the channel's own reset: a clock that stands still must not leave a level of its last life behind.
    always_ff @(posedge lclk or negedge rst_ch_n)
        if (!rst_ch_n) begin
            age     <= '0;
            k_level <= '0;
        end else begin
            if (!age[CLEAR_LG]) age <= age + 1'b1;
            k_level <= {i_run, i_fatal, i_stop, i_tables, i_awake, i_cattrip, i_light, i_shutdown};
        end
    always_ff @(posedge lclk or negedge rst_sb_n)
        if (!rst_sb_n) begin
            k_req <= 1'b0; k_type <= '0; k_quiet <= 1'b0;
        end else begin
            k_req   <= i_req;
            if (i_req && !k_req) k_type <= i_type;      // stands still until the next request
            k_quiet <= i_shut && !l_link;
        end
    hbf_sync #(.W(8)) u_level (.clk(refclk), .rst_n(aon_rst_n), .d(k_level),
                               .q({run, fatal, stopped, tables_ok, awake, cattrip, light, shutdown}));
    hbf_sync #(.W(4)) u_rq    (.clk(refclk), .rst_n(aon_rst_n), .d({k_req, k_type, k_quiet}), .q({rq_valid, rq_type, quiet}));
    hbf_sync #(.W(1), .RST(1'b1)) u_cold (.clk(lclk), .rst_n(rst_sb_n), .d(cold), .q(c_cold));
    // `first` clears registers that have no reset, and does so as long as the reset of the channel lasts. So it is down long before
    // the second reset, no reset raises it, and if the supplies are in doubt it is up at once, also without a clock.
    hbf_sync_rst u_lived (.clk(lclk), .arst_n(lived), .srst_n(1'b1), .rst_n(c_lived));
    hbf_sync_bus #(.W(8)) u_tj (.s_clk(refclk), .s_rst_n(aon_rst_n), .s_d(tj), .d_clk(lclk), .d_rst_n(rst_sb_n), .d_q(c_tj));

    // ------------------------------------------------------------ state of the link for software (0x300..0x31C) and hbf_log
    // [1] flits with a wrong check sum, [2] with a wrong number, [3] times that flits were sent again, [4] retrains,
    // [5] damaged messages between the adapters, [6] flits sent, [7] flits received
    logic [7:0][31:0] lk_adp;                           // all 0 while the adapter is off
    hbf_sync_iso #(.W($bits(lk_adp))) u_iso_lk (.on(l_adp),
        .d({n_rx, n_tx, n_sb, n_train, n_replays, n_seq, n_crc,
            21'd0, k_error, k_down, k_ready, num_mode, err_cause[2:0], f_state}), .q(lk_adp));
    always_comb begin
        lk_stat           = lk_adp;
        lk_stat[0][14:12] = {l_ch, l_link, l_adp};
    end

    // Events: each has a place to wait, because several may come at once and hbf_log takes one per cycle.
    // The three `on` bits arrive in any order, each through its own synchroniser, so a part that was away is told when
    // all are there again. After a reset of the channel itself everything was away: that is no BUCR of type 00 or 01.
    localparam logic [3:0] FDI_ACTIVE = 4'h1, FDI_ERROR = 4'hA, FDI_RETRAIN = 4'hB;
    logic [12:1] due, now;
    logic [3:0]  e_state, e_state_q, pick;
    logic [2:0]  e_cause;
    logic        e_err_q, all_on, e_known, e_adp, e_link, failed;
    assign all_on = l_ch && l_link && l_adp;
    assign failed = e_state == FDI_ERROR && e_state_q != FDI_ERROR;
    hbf_sync_iso #(.W(7)) u_iso_ev  (.on(l_adp),  .d({f_state, err_cause[2:0]}), .q({e_state, e_cause}));
    always_comb begin
        now     = '0;
        now[1]  = e_state == FDI_ACTIVE  && e_state_q != FDI_ACTIVE && e_state_q != FDI_RETRAIN;
        now[2]  = e_state == FDI_RETRAIN && e_state_q != FDI_RETRAIN;
        for (int i = 1; i <= 5; i++) now[i + 2] = failed && e_cause == 3'(i);
        now[8]  = k_error && !e_err_q;
        now[9]  = ev_bad;
        now[10] = all_on && e_known && !e_adp && e_link;
        now[11] = all_on && e_known && !e_link;
        now[12] = failed && e_cause == 3'd6;
        pick    = '0;
        for (int i = 12; i >= 1; i--) if (due[i]) pick = 4'(i);
    end
    always_ff @(posedge lclk or negedge rst_ch_n)
        if (!rst_ch_n) begin
            due <= '0; e_state_q <= '0; e_err_q <= 1'b0; e_known <= 1'b0; e_adp <= 1'b1; e_link <= 1'b1;
            lk_event_valid <= 1'b0; lk_event_code <= '0;
        end else begin
            due            <= now;
            for (int i = 1; i <= 12; i++) if (due[i] && pick != 4'(i)) due[i] <= 1'b1;
            lk_event_valid <= pick != '0;
            lk_event_code  <= pick;
            e_state_q      <= e_state;
            e_err_q        <= k_error;
            e_known        <= e_known || all_on;
            e_adp          <= all_on || (e_adp && l_adp);
            e_link         <= all_on || (e_link && l_link);
        end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    // `open` gates what the link layer says, so it has to be low before that one is reset (tb/hbf_die/cdc.py relies on it).
    logic began;
    initial began = 1'b0;
    always @(posedge lclk) if (!rst_sb_n) began <= 1'b1;
    a_gate: assert property (@(posedge lclk) disable iff (!rst_sb_n || !began) !rst_link_n |-> open == '0);
    a_open: assert property (@(posedge lclk) disable iff (!rst_sb_n || !began) open == {2*PORTS{gate == G_OPEN}});
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`undef SIZE
`default_nettype wire
