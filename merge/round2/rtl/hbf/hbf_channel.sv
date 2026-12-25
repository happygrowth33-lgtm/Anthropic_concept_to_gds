// hbf_channel: one complete channel of the HBF base die, 32 GiB: everything between the four AXI ports that come out
// of the UCIe link and the pins of the core dies.
//
//                          +- hbf_rd_core ------ look-up, lost pages ------------ hbf_blk
//   4 x AXI -- hbf_route --+- hbf_wr_ctl ------- where to, done ----------------/    |    physical block, reads
//                 |        |    \-- hbf_wr_way -- hbf_dat (hbf_wr_dat, hbf_cmd, hbf_boot_dat) -- hbf_pins -- core dies
//                 +- hbf_mgt (hbf_csr, hbf_log, hbf_therm) --- hbf_boot ----/
//
// The parts are the macros of the layout (floor plan: lay/plan/channel.md). In here are wires and registers for long ways (hbf_way),
// nothing else worth a name. Every part has registers at its pins; no part may count on an answer in a fixed cycle, but for
// lk_* and pw_* (LK_LAT of hbf_rd_core). Of the parts:
// - Start: hbf_boot owns the core dies and the tables of hbf_blk (own = 1) until run = 1. hbf_route refuses flash
//   commands as long as run or BUCC.EN is 0.
// - A read asks hbf_blk about its block and hbf_wr_ctl about its page before it senses. What waits there
//   comes from there, all the rest from the array.
// - A plane belongs to the reads until the write path raises wr_busy and rd_lat has fallen. rd_pend: a read waits for this plane.
// - Everybody looks at np_idle_o of hbf_cmd in place of the pins: that one is low from the moment a command is taken.
//
// Page of an address: addr[34:12] = {block of the plane, page of the block, plane}. Answers carry the packet type
// of their command in user[1:0]. One clock, one asynchronous reset for everything in here; the parts
// see its end five cycles later, all in the same cycle (hbf_rst_way).
`default_nettype none
// In the layout the parts are macros of one size and know no parameters.
`ifdef SYNTHESIS
`define SIZE(p)
`else
`define SIZE(p) #p
`endif
module hbf_channel
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_boot_pkg::*;
#(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes, 4..8
    parameter int BLK_LG = 10,                  // 2**BLK_LG pages of a block, 3..10
    parameter int LB_W   = 6,                   // 2**LB_W blocks of a plane that the host sees
    parameter int SPARES = 4,                   // blocks behind them; one more holds the tables
    parameter int STAGES = 4,                   // registers on the way to the core dies and back (hbf_pins); 0 in the layout of the strip
    parameter int UN_LG  = 6                    // 2**UN_LG pages may wait in the write path
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire                             cold,           // steady after reset: the block tables are not valid (hbf_aon)
    input  wire                             first,          // 1 from the time the supplies are in doubt until the channel has been out of
                                                            // reset for 128 cycles, and never again: LOCKOUT, CES, log and counters
                                                            // outlive every reset but the first one (hbf_base_die_ch)

    // host: the four AXI ports of hbf_link_dev
    input  wire  [3:0]                      ar_valid,
    output logic [3:0]                      ar_ready,
    input  wire  [3:0][ID_W-1:0]            ar_id,
    input  wire  [3:0][ADDR_W-1:0]          ar_addr,
    input  wire  [3:0][7:0]                 ar_len,
    input  wire  [3:0][USER_W-1:0]          ar_user,
    output logic [3:0]                      r_valid,
    input  wire  [3:0]                      r_ready,
    output logic [3:0][ID_W-1:0]            r_id,
    output logic [3:0][511:0]               r_data,
    output logic [3:0][2:0]                 r_resp,
    output logic [3:0]                      r_last,
    output logic [3:0][USER_W-1:0]          r_user,
    input  wire  [3:0]                      aw_valid,
    output logic [3:0]                      aw_ready,
    input  wire  [3:0][ID_W-1:0]            aw_id,
    input  wire  [3:0][ADDR_W-1:0]          aw_addr,
    input  wire  [3:0][7:0]                 aw_len,
    input  wire  [3:0][USER_W-1:0]          aw_user,
    input  wire  [3:0]                      w_valid,
    output logic [3:0]                      w_ready,
    input  wire  [3:0][511:0]               w_data,
    input  wire  [3:0]                      w_last,
    output logic [3:0]                      b_valid,
    input  wire  [3:0]                      b_ready,
    output logic [3:0][ID_W-1:0]            b_id,
    output logic [3:0][2:0]                 b_resp,
    output logic [3:0][USER_W-1:0]          b_user,

    output logic                            irq,            // level, to the host over the sideband
    // always-on registers (hbf_aon): all stands until ao_ack
    output logic                            ao_valid,
    input  wire                             ao_ack,         // one cycle, with ao_rdata
    output logic                            ao_we,
    output logic [11:0]                     ao_addr,
    output logic [31:0]                     ao_wdata,
    input  wire  [31:0]                     ao_rdata,
    // registers of this channel through the sideband (hbf_sbreg): all stands until sb_ack
    input  wire                             sb_valid,
    output logic                            sb_ack,         // one cycle, with sb_rdata and sb_err
    input  wire                             sb_we,
    input  wire                             sb_mmio,
    input  wire  [19:0]                     sb_addr,
    input  wire  [31:0]                     sb_wdata,
    output logic [31:0]                     sb_rdata,
    output logic                            sb_err,

    output logic                            rst_req,        // the host wants a reset (BUCR); stands for 256 cycles, or until the reset comes (hbf_csr)
    output logic [1:0]                      rst_type,       // 00 PHY + adapter, 01 + AXI over UCIe, 10 channel
    input  wire  [7:0]                      tj,             // hottest sensor of the stack, 0.5 C per step
    output logic                            cattrip,        // pin
    output logic                            light,          // light throttling
    output logic                            shutdown,       // too hot: take the link down
    output logic                            run,            // BUCSTS.RDY
    output logic                            fatal,          // BUCSTS.BUCFS: the core dies do not answer
    output logic [1:0]                      shst,           // BUCSTS.SHST: 2 = stopped, the power may go
    output logic                            tables_ok,      // to hbf_aon, which makes `cold` for the next start of it
    // the link is lost or about to be reset (gate in hbf_base_die_ch): commands under way are ended in here, their answers
    // are thrown away, half-collected writes are dropped. No new command may come while flush or flushing is 1
    input  wire                             flush,
    output logic                            flushing,       // some cycles after flush, then until all is over
    input  wire                             lk_event_valid, // events of the link for the log, one cycle each
    input  wire  [3:0]                      lk_event_code,
    input  wire  [7:0][31:0]                lk_stat,        // counters of the link, for ADMIN 0x09 and log page 2

    // core dies: two channels, plane p on channel p[0] (3.1 of the plan)
    output logic [1:0]                      nc_valid,
    input  wire  [1:0]                      nc_ready,
    output logic [1:0][2:0]                 nc_op,
    output logic [1:0][PL_LG-1:0]           nc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     nc_row,         // {physical block, page of the block}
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
    input  wire  [1:0][2*CW_W-1:0]          nq_data,
    output logic [1:0]                      ni_valid,
    output logic [1:0][PL_LG-1:0]           ni_plane,
    output logic [1:0][4:0]                 ni_beat,
    output logic [1:0][2*CW_W-1:0]          ni_data,
    // clock and reset for the registers below the strip: the clock passes hbf_dat, no other wire gets there
    output logic [1:0]                      pins_clk,
    output logic [1:0]                      pins_rst_n
);
    localparam int NP    = 1 << PL_LG;
    localparam int LBP_W = LB_W + PL_LG;        // {block of the plane, plane}
    localparam int ROW_W = PB_W + BLK_LG;       // {physical block, page of the block}

    // ------------------------------------------------------------ wires between the parts, named after the ports
    // host side: flash (f_*); everything else over a serial link (m_*, hbf_adm_rt) to hbf_mgt
    logic [3:0]                 f_ar_valid, f_ar_ready, f_r_valid, f_r_ready, f_r_last;
    logic [3:0]                 f_aw_valid, f_aw_ready, f_w_valid, f_w_ready, f_w_last, f_b_valid, f_b_ready;
    logic [3:0][ID_W-1:0]       f_ar_id, f_r_id, f_aw_id, f_b_id;
    logic [3:0][ADDR_W-1:0]     f_ar_addr, f_aw_addr;
    logic [3:0][7:0]            f_ar_len, f_aw_len;
    logic [3:0][USER_W-1:0]     f_ar_user, f_r_user, f_aw_user, f_b_user;
    logic [3:0][511:0]          f_r_data, f_w_data;
    logic [3:0][2:0]            f_r_resp, f_b_resp;
    logic                       m_dn_v, m_up_v, m_up_kind, rd_hold, rd_none;
    logic [1:0]                 m_dn_kind, m_dn_port, m_up_port;
    logic [31:0]                m_dn_d, m_up_d;
    logic [3:0]                 m_w_new, m_r_free, m_b_free, m_ar_free, m_aw_free, m_w_go;
    logic                       f_flushing, ad_wait, cfg_ask, cfg_free;

    // who is idle, start and stop. *_b: at the end of a long way
    logic                       fl_idle, fl_idle_b, rd_idle, wr_idle, blk_idle, dat_idle, quiet, own, en, stop_req, stop_b, run_b, fatal_b, severe;
    logic                       cold_b, first_b, m_cold, tables_b, stop_c, b_run, b_fatal, st_safe, st_safe_b;
    logic [1:0]                 b_shst;
    logic [1:0]                 shst_b;
    logic [2:0]                 st_start, st_start_b;
    logic [31:0]                st_copy, st_copy_b;

    // settings
    logic                       cfg_retry_host, cfg_keep;
    logic [2:0]                 cfg_max_lvl, cfg_max_lvl_b, cfg_cecc_thr;
    logic [15:0]                cfg_batch_wait, thr_gap;
    logic [7:0]                 cfg_max_units, cfg_max_erase, cfg_max_erase_b, thr_max_prog, thr_max_prog_b;
    logic [31:0]                cfg_t_collect;
    logic [1:0]                 cfg_wls, cfg_lost_limit;
    logic [RDC_W-1:0]           cfg_rd_limit;

    // read path and block management, write path
    logic                       lk_valid, lk_retired, lk_over, lk_blank, lk_valid_b, lk_retired_b, lk_over_b, lk_blank_b;
    logic [PAGE_W-BLK_LG-1:0]   lk_block, lk_block_b;
    logic [1:0]                 ue_valid, ue_retire;
    logic [1:0][PAGE_W-1:0]     ue_page;
    logic [PAGE_W-1:0]          pw_page, inv_page;
    logic [PL_LG:0]             pw_tag, fw_tag;
    logic                       pw_hit, pw_part, fw_valid, fw_ready, inv_valid, inv_block;
    logic [4:0]                 fw_pair;
    logic [1:0]                 fw_there;
    logic [1:0][511:0]          fw_data;
    logic [NP-1:0]              wr_busy, rd_lat, rd_pend;

    // the two halves of the write path (cd_*, dc_*); _b: behind the registers between them
    logic [3:0]                 cd_v, cd_v_b, dc_v, dc_v_b;
    logic [511:0]               cd_data, cd_data_b;
    logic [UN_LG+7:0]           cd_bt, cd_bt_b;
    logic [UN_LG+PL_LG:0]       cd_fq, cd_fq_b;
    logic [PB_W+UN_LG+LB_W+BLK_LG+PL_LG:0] cd_go, cd_go_b;
    logic [PL_LG-1:0]           cd_rel, cd_rel_b;
    logic [UN_LG-1:0]           dc_fd, dc_fd_b;
    logic [UN_LG+1:0]           dc_rp, dc_rp_b;

    // write path and block management
    logic                       wb_valid, wb_ready, wa_valid, wa_erase, er_valid, er_ready, ed_valid, ed_fail, ib_valid, ib_ready;
    logic [2:0]                 wb_op, wa_info;
    logic [LBP_W-1:0]           wb_block, ib_block;
    logic [BLK_LG-1:0]          wb_page;
    logic [3:0]                 wa_status;
    logic [PB_W-1:0]            wa_phys, er_phys;
    logic [NEXT_W-1:0]          wa_next;
    logic [PL_LG-1:0]           er_plane, ed_plane;

    // start-up, block management, core dies
    logic                       tb_valid, tb_ready, tb_we, tb_sel, tb_rvalid, walk, walk_done;
    logic [LB_W+PL_LG:0]        tb_addr;
    logic [39:0]                tb_wdata, tb_rdata;
    logic                       tab_dirty, lp_req, lp_gnt;
    logic [PL_LG-1:0]           lp_plane;
    bl_dn_t                     bl_dn;              // narrow link between hbf_boot and hbf_boot_dat in hbf_dat
    bl_up_t                     bl_up;

    logic [99-$bits(bl_dn_t):0] bl_none;            // 0

    // registers and block management
    logic                       ad_valid, ad_ready, ad_done, ad_busy, bm_req, bm_ack, bq_req, bq_ack;
    logic [1:0]                 ad_op, ad_dop;
    logic [ZN_W-1:0]            ad_a, ad_b;
    logic [ZONES-1:0]           ad_zones;
    logic [3:0]                 ad_status;
    logic [15:0]                ad_left, st_pec_max, st_retired, st_bad;
    logic [7:0]                 bm_idx;
    logic [511:0]               bm_data;
    logic [LBP_W-1:0]           bq_block;
    map_t                       bq_map;
    phy_t                       bq_phy;
    logic [31:0]                st_pec_sum, st_avg, st_units, st_pages, st_pages_b, st_erases, st_erases_b;
    logic [2:0]                 st_spare_min;

    // events
    logic [1:0]                 pe_valid, pe_uecc, pe_erased;
    logic [1:0][PAGE_W-1:0]     pe_page;
    logic [1:0][2:0]            pe_lvl, pe_ncorr;
    logic                       we_valid, we_ready, we_valid_b, we_ready_b, lv_valid, lv_ready, be_valid, be_ready, be_valid_b, be_ready_b;
    event_t                     we_event, we_event_b, lv_event, be_event, be_event_b;

    // commands and data for the core dies: read path rc_*, rd_*; l_*: between hbf_dat, hbf_rd_core and hbf_pins
    logic [1:0]                 rc_valid, rc_ready, rd_valid, rd_free;
    logic [1:0]                 l_nc_valid, l_nc_ready, l_nr_ready, l_nd_valid, l_nd_free, l_nq_valid, l_ni_valid;
    logic [1:0][2:0]            rc_op, rc_lvl, l_nc_op, l_nc_lvl;
    logic [1:0][PL_LG-1:0]      rc_plane, rd_plane, l_nc_plane, l_nd_plane, l_ni_plane;
    logic [1:0][PAGE_W-PL_LG-1:0] rc_row;
    logic [1:0][ROW_W-1:0]      l_nc_row;
    logic [1:0][4:0]            rd_beat, l_nd_beat, l_ni_beat;
    logic [1:0][2*CW_W-1:0]     l_nq_data;
    logic [2*CW_W-1:0]          l_ni_data;
    logic [NP-1:0]              l_np_data, l_np_idle, l_np_fail, np_idle_o;
    logic                       bq_own;
    logic [4:0]                 bq_sel;
    logic [71:0]                bq_data;
    logic [1:0]                 mp_valid, ev_valid, ev_ready;
    logic [1:0][LBP_W-1:0]      mp_block, ev_block;
    logic [1:0][BLK_LG-1:0]     mp_page;
    logic [1:0][PB_W-1:0]       mr_phys, ev_phys;

    // ------------------------------------------------------------ resets: one for every part, and for the registers in here one for the top
    // zone, one for those under hbf_wr_ctl, one for those at hbf_boot
    logic                       rst_route_n, rst_rd_n, rst_ctl_n, rst_mgt_n, rst_blk_n, rst_boot_n, rst_dat_n, rst_top_n, rst_mid_n, rst_low_n;
    hbf_rst_way u_rst_route (.clk, .rst_n, .q(rst_route_n));
    hbf_rst_way u_rst_rd    (.clk, .rst_n, .q(rst_rd_n));
    hbf_rst_way u_rst_ctl   (.clk, .rst_n, .q(rst_ctl_n));
    hbf_rst_way u_rst_mgt   (.clk, .rst_n, .q(rst_mgt_n));
    hbf_rst_way u_rst_blk   (.clk, .rst_n, .q(rst_blk_n));
    hbf_rst_way u_rst_boot  (.clk, .rst_n, .q(rst_boot_n));
    hbf_rst_way u_rst_dat   (.clk, .rst_n, .q(rst_dat_n));
    hbf_rst_way u_rst_top   (.clk, .rst_n, .q(rst_top_n));
    hbf_rst_way u_rst_mid   (.clk, .rst_n, .q(rst_mid_n));
    hbf_rst_way u_rst_low   (.clk, .rst_n, .q(rst_low_n));

    // ------------------------------------------------------------ host side
    hbf_route u_route (
        .clk, .rst_n(rst_route_n), .run(run_b), .en, .shst(shst_b), .fatal(fatal_b), .severe, .flush, .flushing, .f_flushing, .fl_idle, .ad_wait, .cfg_ask, .cfg_free,
        .rd_hold, .rd_none, .m_dn_v, .m_dn_kind, .m_dn_port, .m_dn_d, .m_w_new, .m_r_free, .m_b_free, .m_up_v, .m_up_kind, .m_up_port, .m_up_d, .m_ar_free, .m_aw_free, .m_w_go,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_resp, .r_last, .r_user,
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid, .w_ready, .w_data, .w_last,
        .b_valid, .b_ready, .b_id, .b_resp, .b_user,
        .f_ar_valid, .f_ar_ready, .f_ar_id, .f_ar_addr, .f_ar_len, .f_ar_user,
        .f_r_valid, .f_r_ready, .f_r_id, .f_r_data, .f_r_resp, .f_r_last, .f_r_user,
        .f_aw_valid, .f_aw_ready, .f_aw_id, .f_aw_addr, .f_aw_len, .f_aw_user, .f_w_valid, .f_w_ready, .f_w_data, .f_w_last,
        .f_b_valid, .f_b_ready, .f_b_id, .f_b_resp, .f_b_user);

    // ------------------------------------------------------------ registers, log, heat; from and to the top zone over 0.8 mm
    logic             a_valid, a_ack, a_we, s_valid, s_ack, s_we, s_mmio, s_err, m_event_valid, m_irq, m_rst_req, m_cattrip, m_light, m_shutdown;
    logic [11:0]      a_addr;
    logic [19:0]      s_addr;
    logic [31:0]      a_wdata, a_rdata, s_wdata, s_rdata, lk_word, lk_word_t;
    logic [2:0]       lk_idx, lk_idx_t;
    logic [3:0]       m_event_code;
    logic [1:0]       m_rst_type;
    logic [7:0]       m_tj;
    hbf_way_req #(.QW(1 + 12 + 32), .AW(32)) u_way_ao (.clk, .s_rst_n(rst_mid_n), .d_rst_n(rst_top_n), .s_valid(a_valid), .s_q({a_we, a_addr, a_wdata}), .s_ack(a_ack), .s_a(a_rdata),
        .d_valid(ao_valid), .d_q({ao_we, ao_addr, ao_wdata}), .d_ack(ao_ack), .d_a(ao_rdata));
    hbf_way_req #(.QW(1 + 1 + 20 + 32), .AW(33)) u_way_sb (.clk, .s_rst_n(rst_top_n), .d_rst_n(rst_mid_n), .s_valid(sb_valid), .s_q({sb_we, sb_mmio, sb_addr, sb_wdata}), .s_ack(sb_ack), .s_a({sb_err, sb_rdata}),
        .d_valid(s_valid), .d_q({s_we, s_mmio, s_addr, s_wdata}), .d_ack(s_ack), .d_a({s_err, s_rdata}));
    // the counters of the link one after the other; hbf_mgt puts them together again
    always_ff @(posedge clk or negedge rst_top_n)
        if (!rst_top_n) lk_idx_t <= '0;
        else            lk_idx_t <= lk_idx_t + 1'b1;
    logic [2:0]       lk_idx_q;
    always_ff @(posedge clk) {lk_idx_q, lk_word_t} <= {lk_idx_t, lk_stat[lk_idx_t]};
    hbf_way #(.W(35 + 8)) u_way_lk (.clk, .d({lk_idx_q, lk_word_t, tj}), .q({lk_idx, lk_word, m_tj}));
    hbf_way #(.W(2), .N(2)) u_way_cold (.clk, .d({cold, first}), .q({cold_b, first_b}));
    hbf_way #(.W(5), .N(2)) u_way_ev (.clk, .d({lk_event_valid, lk_event_code}), .q({m_event_valid, m_event_code}));
    hbf_way #(.W(7)) u_way_up (.clk, .d({m_irq, m_rst_req, m_rst_type, m_cattrip, m_light, m_shutdown}), .q({irq, rst_req, rst_type, cattrip, light, shutdown}));

    hbf_mgt `SIZE((.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W))) u_mgt (
        .clk, .rst_n(rst_mgt_n), .cold(first_b), .m_dn_v, .m_dn_kind, .m_dn_port, .m_dn_d, .m_w_new, .m_r_free, .m_b_free, .m_up_v, .m_up_kind, .m_up_port, .m_up_d, .m_ar_free, .m_aw_free, .m_w_go,
        .rd_hold, .rd_none, .rd_idle, .flushing, .ad_wait, .cfg_ask, .cfg_free, .en, .stop_req, .severe,
        .lk_idx, .lk_word, .lk_event_valid(m_event_valid), .lk_event_code(m_event_code),
        .ao_valid(a_valid), .ao_we(a_we), .ao_addr(a_addr), .ao_wdata(a_wdata), .ao_ack(a_ack), .ao_rdata(a_rdata),
        .sb_valid(s_valid), .sb_we(s_we), .sb_mmio(s_mmio), .sb_addr(s_addr), .sb_wdata(s_wdata), .sb_ack(s_ack), .sb_err(s_err), .sb_rdata(s_rdata),
        .irq(m_irq), .rst_req(m_rst_req), .rst_type(m_rst_type), .cattrip(m_cattrip), .light(m_light), .shutdown(m_shutdown), .tj(m_tj),
        .cfg_retry_host, .cfg_max_lvl, .cfg_cecc_thr, .cfg_batch_wait, .thr_gap,
        .pe_valid, .pe_page, .pe_lvl, .pe_ncorr, .pe_uecc, .pe_erased,
        .cfg_max_units, .cfg_max_erase, .thr_max_prog, .cfg_t_collect, .st_units, .st_pages(st_pages_b), .st_erases(st_erases_b),
        .we_valid(we_valid_b), .we_ready(we_ready_b), .we_event(we_event_b),
        .cfg_wls, .cfg_lost_limit, .cfg_keep, .cfg_rd_limit,
        .ad_valid, .ad_ready, .ad_op, .ad_a, .ad_b, .ad_zones, .ad_done, .ad_dop, .ad_status, .ad_busy, .ad_left,
        .bm_req, .bm_idx, .bm_ack, .bm_data, .bq_req, .bq_block, .bq_ack, .bq_map, .bq_phy,
        .st_pec_sum, .st_pec_max, .st_avg, .st_retired, .st_bad, .st_spare_min, .lv_valid, .lv_ready, .lv_event,
        .run(run_b), .fatal(fatal_b), .shst(shst_b), .st_start(st_start_b), .st_copy(st_copy_b), .st_safe(st_safe_b),
        .be_valid(be_valid_b), .be_ready(be_ready_b), .be_event(be_event_b));

    // ------------------------------------------------------------ read path
    hbf_rd_core `SIZE((.PL_LG(PL_LG), .BLK_LG(BLK_LG))) u_rd (
        .clk, .rst_n(rst_rd_n), .cfg_retry_host, .cfg_max_lvl, .cfg_cecc_thr, .cfg_batch_wait, .cfg_thr_gap(thr_gap),
        .thr_severe(severe), .idle(rd_idle),
        .ar_valid(f_ar_valid), .ar_ready(f_ar_ready), .ar_id(f_ar_id), .ar_addr(f_ar_addr), .ar_len(f_ar_len), .ar_user(f_ar_user),
        .r_valid(f_r_valid), .r_ready(f_r_ready), .r_id(f_r_id), .r_data(f_r_data), .r_resp(f_r_resp), .r_last(f_r_last), .r_user(f_r_user),
        .lk_valid, .lk_block, .lk_retired, .lk_over, .lk_blank,
        .ue_valid, .ue_page, .ue_retire, .pe_valid, .pe_page, .pe_lvl, .pe_ncorr, .pe_uecc, .pe_erased,
        .pw_page, .pw_tag, .pw_hit, .pw_part, .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data,
        .inv_valid, .inv_page, .inv_block, .wr_busy, .rd_lat, .rd_pend,
        .nc_valid(rc_valid), .nc_ready(rc_ready), .nc_op(rc_op), .nc_plane(rc_plane), .nc_row(rc_row), .nc_lvl(rc_lvl),
        .np_data(l_np_data), .np_idle(np_idle_o),
        .nd_valid(rd_valid), .nd_plane(rd_plane), .nd_beat(rd_beat), .nd_free(rd_free),
        .nq_valid(l_nq_valid), .nq_data(l_nq_data), .bq_own, .bq_sel, .bq_data);

    // Look-ups: the answers have to stand at the pins of hbf_rd_core exactly 4 cycles after lk_valid (its LK_LAT). hbf_blk takes one, so a
    // register goes in front of the question and two behind the answer; hbf_wr_ctl has the same three behind its pins. Both see the question
    // in the same cycle: a page leaves hbf_wr_ctl only when hbf_blk has it, so a read finds it in one of them.
    hbf_way #(.W(1 + PAGE_W - BLK_LG)) u_way_lq (.clk, .d({lk_valid, lk_block}), .q({lk_valid_b, lk_block_b}));
    hbf_way #(.W(3), .N(2))            u_way_la (.clk, .d({lk_retired_b, lk_over_b, lk_blank_b}), .q({lk_retired, lk_over, lk_blank}));

    // ------------------------------------------------------------ write path: the host's half, 0.9 mm, the half at the core dies
    logic                       ic_valid, ic_ready;     // from u_way_ib: the contents of a block are gone
    logic [LBP_W-1:0]           ic_block;
    hbf_wr_ctl `SIZE((.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG))) u_ctl (
        .clk, .rst_n(rst_ctl_n), .wr_idle, .cfg_max_units, .cfg_t_collect, .cfg_severe(severe), .stop(stop_b), .flush(f_flushing),
        .aw_valid(f_aw_valid), .aw_ready(f_aw_ready), .aw_id(f_aw_id), .aw_addr(f_aw_addr), .aw_len(f_aw_len), .aw_user(f_aw_user),
        .w_valid(f_w_valid), .w_ready(f_w_ready), .w_data(f_w_data),
        .b_valid(f_b_valid), .b_ready(f_b_ready), .b_id(f_b_id), .b_resp(f_b_resp), .b_user(f_b_user),
        .pw_valid(lk_valid), .pw_page, .pw_tag, .pw_hit, .pw_part, .inv_valid, .inv_page, .inv_block,
        .wb_valid, .wb_ready, .wb_op, .wb_block, .wb_page, .wa_valid, .wa_status, .wa_info, .wa_phys, .wa_erase, .wa_next,
        .ib_valid(ic_valid), .ib_ready(ic_ready), .ib_block(ic_block), .st_units,
        .cd_v, .cd_data, .cd_bt, .cd_fq, .cd_go, .cd_rel, .dc_v(dc_v_b), .dc_fd(dc_fd_b), .dc_rp(dc_rp_b));
    always_ff @(posedge clk or negedge rst_mid_n)
        if (!rst_mid_n) stop_b <= 1'b1;
        else            stop_b <= !en || stop_req;
    hbf_wr_way #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG)) u_way_wr (.clk, .rst_n(rst_mid_n),
        .cd_v_i(cd_v), .cd_data_i(cd_data), .cd_bt_i(cd_bt), .cd_fq_i(cd_fq), .cd_go_i(cd_go), .cd_rel_i(cd_rel), .dc_v_o(dc_v_b), .dc_fd_o(dc_fd_b), .dc_rp_o(dc_rp_b),
        .cd_v_o(cd_v_b), .cd_data_o(cd_data_b), .cd_bt_o(cd_bt_b), .cd_fq_o(cd_fq_b), .cd_go_o(cd_go_b), .cd_rel_o(cd_rel_b), .dc_v_i(dc_v), .dc_fd_i(dc_fd), .dc_rp_i(dc_rp));

    hbf_dat `SIZE((.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG))) u_dat (
        .clk, .rst_n(rst_dat_n), .ck_th_i(clk), .ck_th_o(pins_clk), .pins_rst_n, .cfg_max_prog(thr_max_prog_b), .cfg_max_erase(cfg_max_erase_b),
        .cd_v(cd_v_b), .cd_data(cd_data_b), .cd_bt(cd_bt_b), .cd_fq(cd_fq_b), .cd_go(cd_go_b), .cd_rel(cd_rel_b), .dc_v, .dc_fd, .dc_rp,
        .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data, .wr_busy, .rd_lat, .rd_pend,
        .rc_valid, .rc_ready, .rc_op, .rc_plane, .rc_row, .rc_lvl, .rd_valid, .rd_plane, .rd_beat, .rd_free, .np_idle_o, .bq_own, .bq_sel, .bq_data,
        .er_valid, .er_ready, .er_plane, .er_phys, .ed_valid, .ed_plane, .ed_fail,
        .mp_valid, .mp_block, .mp_page, .mr_phys, .ev_valid, .ev_ready, .ev_block, .ev_phys,
        .lp_req, .lp_plane, .lp_gnt,
        .own(!bl_dn.open), .bl_v(bl_dn.v), .bl_op(bl_dn.op), .bl_d(bl_dn.d), .bu_ack(bl_up.ack), .bu_left(bl_up.left), .bu_v(bl_up.v), .bu_d(bl_up.d),
        .bu_idle(bl_up.idle), .bu_data(bl_up.data), .bu_fail(bl_up.fail), .bu_rdy(bl_up.rdy), .bu_calm(bl_up.calm), .idle(dat_idle), .we_valid, .we_ready, .we_event, .st_pages, .st_erases,
        .nc_valid(l_nc_valid), .nc_ready(l_nc_ready), .nr_ready(l_nr_ready), .nc_op(l_nc_op), .nc_plane(l_nc_plane), .nc_row(l_nc_row), .nc_lvl(l_nc_lvl),
        .nd_valid(l_nd_valid), .nd_plane(l_nd_plane), .nd_beat(l_nd_beat), .nd_free(l_nd_free), .nq_valid(l_nq_valid),
        .np_data(l_np_data), .np_idle(l_np_idle), .np_fail(l_np_fail),
        .ni_valid(l_ni_valid), .ni_plane(l_ni_plane), .ni_beat(l_ni_beat), .ni_data(l_ni_data));

    // ------------------------------------------------------------ block management
    // ib_ready is no mere "taken": the write path has thrown away what it had of this block. So the request stands until this answer
    // has come back, and nobody answers in between
    hbf_way_req #(.QW(LBP_W), .N(0)) u_way_ib (.clk, .s_rst_n(rst_mid_n), .d_rst_n(rst_mid_n), .s_valid(ib_valid), .s_q(ib_block), .s_ack(ib_ready), .s_a(),
        .d_valid(ic_valid), .d_q(ic_block), .d_ack(ic_ready), .d_a(1'b0));
    hbf_blk `SIZE((.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES))) u_blk (
        .clk, .rst_n(rst_blk_n), .idle(blk_idle), .cfg_wls, .cfg_keep, .cfg_rd_limit, .cfg_lost_limit,
        .lk_valid(lk_valid_b), .lk_block(lk_block_b), .lk_retired(lk_retired_b), .lk_over(lk_over_b), .lk_blank(lk_blank_b), .ue_valid, .ue_page, .ue_retire,
        .mp_valid, .mp_block, .mp_page, .mr_phys, .ev_valid, .ev_ready, .ev_block, .ev_phys,
        .wb_valid, .wb_ready, .wb_op, .wb_block, .wb_page, .wa_valid, .wa_status, .wa_info, .wa_phys, .wa_erase, .wa_next,
        .er_valid, .er_ready, .er_plane, .er_phys, .ed_valid, .ed_plane, .ed_fail, .ib_valid, .ib_ready, .ib_block,
        .ad_valid, .ad_ready, .ad_op, .ad_a, .ad_b, .ad_zones, .ad_done, .ad_dop, .ad_status, .ad_busy, .ad_left, .ad_stop(stop_req),
        .bm_req, .bm_idx, .bm_ack, .bm_data, .bq_req, .bq_block, .bq_ack, .bq_map, .bq_phy,
        .own, .tb_valid, .tb_ready, .tb_we, .tb_sel, .tb_addr, .tb_wdata, .tb_rvalid, .tb_rdata, .walk, .walk_done, .tab_dirty,
        .lv_valid, .lv_ready, .lv_event, .st_pec_sum, .st_pec_max, .st_avg, .st_retired, .st_bad, .st_spare_min);

    // ------------------------------------------------------------ start and stop, 0.6 mm from hbf_mgt
    logic [4:0]                 idle_q;                 // from every side of the strip: one register each before they meet
    always_ff @(posedge clk or negedge rst_low_n)
        if (!rst_low_n) {quiet, idle_q} <= '0;
        else begin
            idle_q <= {fl_idle_b, rd_idle, wr_idle, blk_idle, dat_idle};
            quiet  <= &idle_q;
        end
    hbf_way #(.W(4)) u_way_bt (.clk, .d({stop_req, cfg_max_lvl}), .q({stop_c, cfg_max_lvl_b}));
    hbf_way #(.W(1)) u_way_c2 (.clk, .d(cold_b), .q(m_cold));
    hbf_way #(.W(1)) u_way_fi (.clk, .d(fl_idle), .q(fl_idle_b));
    hbf_way #(.W(1), .N(2)) u_way_tb (.clk, .d(tables_b), .q(tables_ok));
    hbf_boot `SIZE((.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES))) u_boot (
        .clk, .rst_n(rst_boot_n), .cold(m_cold), .tables_ok(tables_b), .stop_req(stop_c), .quiet, .st_safe, .own, .run(b_run), .shst(b_shst), .fatal(b_fatal), .tab_dirty,
        .st_start, .st_copy, .cfg_max_lvl(cfg_max_lvl_b),
        .tb_valid, .tb_ready, .tb_we, .tb_sel, .tb_addr, .tb_wdata, .tb_rvalid, .tb_rdata, .walk, .walk_done,
        .lp_req, .lp_plane, .lp_gnt, .be_valid, .be_ready, .be_event, .bl_o({bl_none, bl_dn}), .bl_i(90'(bl_up)));
    hbf_way #(.W(5 + 35)) u_way_st (.clk, .d({b_run, b_fatal, b_shst, st_safe, st_start, st_copy}), .q({run_b, fatal_b, shst_b, st_safe_b, st_start_b, st_copy_b}));
    hbf_way #(.W(4)) u_way_run (.clk, .d({run_b, fatal_b, shst_b}), .q({run, fatal, shst}));
    hbf_way_vr #(.W($bits(event_t))) u_way_be (.clk, .rst_n(rst_low_n), .i_valid(be_valid), .i_ready(be_ready), .i_data(be_event), .o_valid(be_valid_b), .o_ready(be_ready_b), .o_data(be_event_b));

    // ------------------------------------------------------------ between hbf_mgt and hbf_dat, 0.8 mm
    hbf_way #(.W(16 + 64)) u_way_cf (.clk, .d({thr_max_prog, cfg_max_erase, st_pages, st_erases}), .q({thr_max_prog_b, cfg_max_erase_b, st_pages_b, st_erases_b}));
    hbf_way_vr #(.W($bits(event_t))) u_way_we (.clk, .rst_n(rst_low_n), .i_valid(we_valid), .i_ready(we_ready), .i_data(we_event), .o_valid(we_valid_b), .o_ready(we_ready_b), .o_data(we_event_b));

    // ------------------------------------------------------------ core dies
    hbf_pins #(.PL_LG(PL_LG), .ROW_W(ROW_W), .DAT_W(2*CW_W), .STAGES(STAGES)) u_pins (
        .clk, .rst_n(rst_dat_n), .l_nc_valid, .l_nc_ready, .l_nc_op, .l_nc_plane, .l_nc_row, .l_nc_lvl, .l_nr_ready, .l_np_data, .l_np_idle, .l_np_fail,
        .l_nd_valid, .l_nd_plane, .l_nd_beat, .l_nd_free, .l_nq_valid, .l_nq_data, .l_ni_valid, .l_ni_plane, .l_ni_beat, .l_ni_data({2{l_ni_data}}),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .nr_ready, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data);

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    // The layout gives the way ad_op -> hbf_blk -> ad_ready two cycles: ad_op stands a cycle before ad_valid, and ad_ready counts only with ad_valid.
    a_ad_op: assert property (@(posedge clk) disable iff (!rst_mgt_n) ad_valid |-> $stable(ad_op));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`undef SIZE
`default_nettype wire
