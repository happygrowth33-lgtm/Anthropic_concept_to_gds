// hbf_channel: one complete channel of the HBF base die, 32 GiB: everything between the four AXI ports that come out
// of the UCIe link and the pins of the core dies.
//
//                          +- hbf_rd_core --- look-up, lost pages --- hbf_blk
//   4 x AXI -- hbf_route --+- hbf_wr_core --- where to, done -------/    |     physical block, reads
//                          |       both and hbf_boot -------------- hbf_cmd -- hbf_pins -- core dies
//                          +- hbf_csr -- settings; hbf_log <- events of all; hbf_therm -> throttling
//
// In here are wires and the memory of the log, nothing else worth a name. Of the other parts:
// - Start: hbf_boot owns the core dies and the tables of hbf_blk (own = 1) until run = 1. hbf_route refuses flash
//   commands as long as run or BUCC.EN is 0.
// - A read asks hbf_blk about its block and hbf_wr_core about its page before it senses. What waits there
//   comes from there, all the rest from the array.
// - A plane belongs to the reads until the write path raises wr_busy and rd_lat has fallen.
// - Everybody looks at np_idle_o of hbf_cmd in place of the pins: that one is low from the moment a command is taken.
//
// Page of an address: addr[34:12] = {block of the plane, page of the block, plane}. Answers carry the packet type
// of their command in user[1:0]. One clock, one asynchronous reset for everything in here.
`default_nettype none
module hbf_channel
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes, 4..8
    parameter int BLK_LG = 10,                  // 2**BLK_LG pages of a block, 3..10
    parameter int LB_W   = 6,                   // 2**LB_W blocks of a plane that the host sees
    parameter int SPARES = 4,                   // blocks behind them; one more holds the tables
    parameter int STAGES = 4                    // registers on the way to the core dies and back (hbf_pins)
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

    output logic                            rst_req,        // the host wants a reset (BUCR); level until it comes
    output logic [1:0]                      rst_type,       // 00 PHY + adapter, 01 + AXI over UCIe, 10 channel
    input  wire  [7:0]                      tj,             // hottest sensor of the stack, 0.5 C per step
    output logic                            cattrip,        // pin
    output logic                            light,          // light throttling
    output logic                            shutdown,       // too hot: take the link down
    output logic                            run,            // BUCSTS.RDY
    output logic                            fatal,          // BUCSTS.BUCFS: the core dies do not answer
    output logic [1:0]                      shst,           // BUCSTS.SHST: 2 = stopped, the power may go
    output logic                            tables_ok,      // to hbf_aon, which makes `cold` for the next start of it
    // the link is lost or about to be reset (hbf_base_die_gate): commands under way are ended in here, their answers
    // are thrown away, half-collected writes are dropped. No new command may come while flush or flushing is 1
    input  wire                             flush,
    output logic                            flushing,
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
    output logic [1:0][2*CW_W-1:0]          ni_data
);
    localparam int NP    = 1 << PL_LG;
    localparam int LBP_W = LB_W + PL_LG;        // {block of the plane, plane}
    localparam int ROW_W = PB_W + BLK_LG;       // {physical block, page of the block}

    // ------------------------------------------------------------ wires between the parts, named after the ports
    // host side: flash (f_*) and everything else (m_*)
    logic [3:0]                 f_ar_valid, f_ar_ready, f_r_valid, f_r_ready, f_r_last;
    logic [3:0]                 f_aw_valid, f_aw_ready, f_w_valid, f_w_ready, f_w_last, f_b_valid, f_b_ready;
    logic [3:0][ID_W-1:0]       f_ar_id, f_r_id, f_aw_id, f_b_id;
    logic [3:0][ADDR_W-1:0]     f_ar_addr, f_aw_addr;
    logic [3:0][7:0]            f_ar_len, f_aw_len;
    logic [3:0][USER_W-1:0]     f_ar_user, f_r_user, f_aw_user, f_b_user;
    logic [3:0][511:0]          f_r_data, f_w_data;
    logic [3:0][2:0]            f_r_resp, f_b_resp;
    logic [3:0]                 m_ar_valid, m_ar_ready, m_r_valid, m_r_ready, m_r_last;
    logic [3:0]                 m_aw_valid, m_aw_ready, m_w_valid, m_w_ready, m_w_last, m_b_valid, m_b_ready;
    logic [3:0][ID_W-1:0]       m_ar_id, m_r_id, m_aw_id, m_b_id;
    logic [3:0][ADDR_W-1:0]     m_ar_addr, m_aw_addr;
    logic [3:0][7:0]            m_ar_len, m_aw_len;
    logic [3:0][USER_W-1:0]     m_ar_user, m_r_user, m_aw_user, m_b_user;
    logic [3:0][511:0]          m_r_data, m_w_data;
    logic [3:0][2:0]            m_r_resp, m_b_resp;

    // who is idle, start and stop
    logic                       fl_idle, rd_idle, wr_idle, blk_idle, cmd_idle, quiet, own, en, stop_req, ad_wait;
    logic                       rd_hold, rd_none;           // no flash reads while two zones are exchanged
    logic                       st_safe;                    // the power may go
    logic [2:0]                 st_start;
    logic [31:0]                st_copy;

    // settings
    logic                       cfg_retry_host, cfg_keep;
    logic [2:0]                 cfg_max_lvl, cfg_cecc_thr;
    logic [15:0]                cfg_batch_wait, cfg_gap_min, cfg_gap_max;
    logic [7:0]                 cfg_max_units, cfg_max_erase, cfg_max_prog, cfg_shut, cfg_step, cfg_prop;
    logic [31:0]                cfg_t_collect;
    logic [1:0]                 cfg_wls, cfg_lost_limit;
    logic [RDC_W-1:0]           cfg_rd_limit;
    logic [23:0]                cfg_tttemp, cfg_period;
    logic [15:0]                thr_gap;
    logic [7:0]                 thr_max_prog;
    logic                       severe, ces, ces_clr;
    logic [7:0]                 st_tj;
    logic [15:0]                st_share;

    // read path and block management, write path
    logic                       lk_valid, lk_retired, lk_over, lk_blank;
    logic [PAGE_W-BLK_LG-1:0]   lk_block;
    logic [1:0]                 ue_valid, ue_retire;
    logic [1:0][PAGE_W-1:0]     ue_page;
    logic [PAGE_W-1:0]          pw_page, inv_page;
    logic [PL_LG:0]             pw_tag, fw_tag;
    logic                       pw_hit, pw_part, fw_valid, fw_ready, inv_valid, inv_block;
    logic [4:0]                 fw_pair;
    logic [1:0]                 fw_there;
    logic [1:0][511:0]          fw_data;
    logic [NP-1:0]              wr_busy, rd_lat, rd_pend;

    // write path and block management
    logic                       wb_valid, wb_ready, wa_valid, wa_erase, er_valid, er_ready, ed_valid, ed_fail, ib_valid, ib_ready;
    logic [2:0]                 wb_op, wa_info;
    logic [LBP_W-1:0]           wb_block, ib_block;
    logic [BLK_LG-1:0]          wb_page;
    logic [3:0]                 wa_status;
    logic [PB_W-1:0]            wa_phys, er_phys;
    logic [NEXT_W-1:0]          wa_next;
    logic [PL_LG-1:0]           er_plane, ed_plane;

    // start-up and block management
    logic                       tb_valid, tb_ready, tb_we, tb_sel, tb_rvalid, walk, walk_done;
    logic [LB_W+PL_LG:0]        tb_addr;
    logic [39:0]                tb_wdata, tb_rdata;
    logic                       tab_dirty, lp_req, lp_gnt;
    logic [PL_LG-1:0]           lp_plane;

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
    logic [31:0]                st_pec_sum, st_avg, st_units, st_pages, st_erases;
    logic [2:0]                 st_spare_min;

    // events, log
    logic [1:0]                 pe_valid, pe_uecc, pe_erased;
    logic [1:0][PAGE_W-1:0]     pe_page;
    logic [1:0][2:0]            pe_lvl, pe_ncorr;
    logic                       we_valid, we_ready, lv_valid, lv_ready, be_valid, be_ready, he_valid, he_ready;
    event_t                     we_event, lv_event, be_event, he_event;
    logic                       lg_req, lg_ack, lg_none, lg_snap, lg_forget, lm_we, lm_re;
    logic [2:0]                 lg_page;
    logic [5:0]                 lg_beat;
    logic [511:0]               lg_data;
    logic [1:0]                 lg_grade;
    logic [15:0]                lg_interval;
    logic [10:0]                lg_kind;
    logic [14:0]                lg_cause;
    logic [4:0][31:0]           lg_count;
    logic [7:0]                 lm_waddr, lm_raddr;
    logic [127:0]               lm_wdata, lm_rdata;

    // commands and data for the core dies: read path rc_*, rd_*; write path wc_*, wi_*; start-up bc_*, bd_*, bi_*;
    // l_* between hbf_cmd and hbf_pins
    logic [1:0]                 rc_valid, rc_ready, rd_valid, rd_free, wc_valid, wc_ready, wi_valid;
    logic [1:0]                 bc_valid, bc_ready, bd_valid, bd_free, bi_valid, bi_ready;
    logic [1:0]                 l_nc_valid, l_nc_ready, l_nr_ready, l_nd_valid, l_nd_free, l_nq_valid, l_ni_valid;
    logic [1:0][2:0]            rc_op, rc_lvl, wc_op, bc_op, bc_lvl, l_nc_op, l_nc_lvl;
    logic [1:0][PL_LG-1:0]      rc_plane, rd_plane, wc_plane, wi_plane, bc_plane, bd_plane, bi_plane, l_nc_plane, l_nd_plane, l_ni_plane;
    logic [1:0][PAGE_W-PL_LG-1:0] rc_row;
    logic [1:0][ROW_W-1:0]      wc_row, bc_row, l_nc_row;
    logic [1:0][4:0]            rd_beat, wi_beat, bd_beat, bi_beat, l_nd_beat, l_ni_beat;
    logic [1:0][2*CW_W-1:0]     wi_data, bi_data, l_nq_data, l_ni_data;
    logic [NP-1:0]              l_np_data, l_np_idle, l_np_fail, np_idle_o;
    logic [1:0]                 mp_valid, ev_valid, ev_ready;
    logic [1:0][LBP_W-1:0]      mp_block, ev_block;
    logic [1:0][BLK_LG-1:0]     mp_page;
    logic [1:0][PB_W-1:0]       mr_phys, ev_phys;

    // ------------------------------------------------------------ host side
    hbf_route u_route (
        .clk, .rst_n, .run, .en, .shst, .fatal, .severe, .flush, .flushing, .fl_idle, .rd_hold, .rd_none, .ad_wait,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_resp, .r_last, .r_user,
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid, .w_ready, .w_data, .w_last,
        .b_valid, .b_ready, .b_id, .b_resp, .b_user,
        .f_ar_valid, .f_ar_ready, .f_ar_id, .f_ar_addr, .f_ar_len, .f_ar_user,
        .f_r_valid, .f_r_ready, .f_r_id, .f_r_data, .f_r_resp, .f_r_last, .f_r_user,
        .f_aw_valid, .f_aw_ready, .f_aw_id, .f_aw_addr, .f_aw_len, .f_aw_user, .f_w_valid, .f_w_ready, .f_w_data, .f_w_last,
        .f_b_valid, .f_b_ready, .f_b_id, .f_b_resp, .f_b_user,
        .m_ar_valid, .m_ar_ready, .m_ar_id, .m_ar_addr, .m_ar_len, .m_ar_user,
        .m_r_valid, .m_r_ready, .m_r_id, .m_r_data, .m_r_resp, .m_r_last, .m_r_user,
        .m_aw_valid, .m_aw_ready, .m_aw_id, .m_aw_addr, .m_aw_len, .m_aw_user, .m_w_valid, .m_w_ready, .m_w_data, .m_w_last,
        .m_b_valid, .m_b_ready, .m_b_id, .m_b_resp, .m_b_user);

    hbf_csr #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) u_csr (
        .clk, .rst_n, .cold(first), .flushing, .fl_idle, .rd_hold, .rd_none, .rd_idle, .ad_wait, .lk_stat,
        .m_ar_valid, .m_ar_ready, .m_ar_id, .m_ar_addr, .m_ar_len, .m_ar_user,
        .m_r_valid, .m_r_ready, .m_r_id, .m_r_data, .m_r_resp, .m_r_last, .m_r_user,
        .m_aw_valid, .m_aw_ready, .m_aw_id, .m_aw_addr, .m_aw_len, .m_aw_user, .m_w_valid, .m_w_ready, .m_w_data, .m_w_last,
        .m_b_valid, .m_b_ready, .m_b_id, .m_b_resp, .m_b_user,
        .ao_valid, .ao_ack, .ao_we, .ao_addr, .ao_wdata, .ao_rdata,
        .sb_valid, .sb_ack, .sb_we, .sb_mmio, .sb_addr, .sb_wdata, .sb_rdata, .sb_err,
        .rst_req, .rst_type, .en, .stop_req, .run, .shst, .fatal, .st_start, .st_copy, .st_safe, .irq, .lockout(),
        .cfg_retry_host, .cfg_max_lvl, .cfg_cecc_thr, .cfg_batch_wait, .cfg_max_units, .cfg_t_collect, .cfg_max_erase,
        .cfg_wls, .cfg_keep, .cfg_rd_limit, .cfg_lost_limit,
        .cfg_tttemp, .cfg_shut, .cfg_period, .cfg_step, .cfg_prop, .cfg_gap_min, .cfg_gap_max, .cfg_max_prog,
        .light, .severe, .shutdown, .ces, .ces_clr, .st_tj, .st_share,
        .ad_valid, .ad_ready, .ad_op, .ad_a, .ad_b, .ad_zones, .ad_done, .ad_dop, .ad_status, .ad_left,
        .bm_req, .bm_idx, .bm_ack, .bm_data, .bq_req, .bq_block, .bq_ack, .bq_map, .bq_phy,
        .st_pec_max, .st_avg, .st_retired, .st_bad, .st_spare_min,
        .lg_req, .lg_page, .lg_beat, .lg_ack, .lg_data, .lg_none, .lg_grade, .lg_interval, .lg_snap, .lg_forget, .lg_kind,
        .lg_cause, .lg_count);

    // ------------------------------------------------------------ read path
    hbf_rd_core #(.PL_LG(PL_LG), .BLK_LG(BLK_LG)) u_rd (
        .clk, .rst_n, .cfg_retry_host, .cfg_max_lvl, .cfg_cecc_thr, .cfg_batch_wait, .cfg_thr_gap(thr_gap),
        .thr_severe(severe), .idle(rd_idle),
        .ar_valid(f_ar_valid), .ar_ready(f_ar_ready), .ar_id(f_ar_id), .ar_addr(f_ar_addr), .ar_len(f_ar_len), .ar_user(f_ar_user),
        .r_valid(f_r_valid), .r_ready(f_r_ready), .r_id(f_r_id), .r_data(f_r_data), .r_resp(f_r_resp), .r_last(f_r_last), .r_user(f_r_user),
        .lk_valid, .lk_block, .lk_retired, .lk_over, .lk_blank, .ev_sense(), .ev_block(),       // hbf_cmd reports the senses
        .ue_valid, .ue_page, .ue_retire, .pe_valid, .pe_page, .pe_lvl, .pe_ncorr, .pe_uecc, .pe_erased,
        .pw_page, .pw_tag, .pw_hit, .pw_part, .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data,
        .inv_valid, .inv_page, .inv_block, .wr_busy, .rd_pend, .rd_lat,
        .nc_valid(rc_valid), .nc_ready(rc_ready), .nc_op(rc_op), .nc_plane(rc_plane), .nc_row(rc_row), .nc_lvl(rc_lvl),
        .np_data(l_np_data), .np_idle(np_idle_o),
        .nd_valid(rd_valid), .nd_plane(rd_plane), .nd_beat(rd_beat), .nd_free(rd_free),
        .nq_valid(l_nq_valid & {2{!own}}), .nq_data(l_nq_data));        // it counts what comes; pages of hbf_boot are not its own

    // ------------------------------------------------------------ write path
    hbf_wr_core #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) u_wr (
        .clk, .rst_n, .wr_idle, .cfg_max_units, .cfg_t_collect, .cfg_max_prog(thr_max_prog), .cfg_max_erase, .cfg_severe(severe),
        .stop(!en || stop_req), .flush(flushing),
        .aw_valid(f_aw_valid), .aw_ready(f_aw_ready), .aw_id(f_aw_id), .aw_addr(f_aw_addr), .aw_len(f_aw_len), .aw_user(f_aw_user),
        .w_valid(f_w_valid), .w_ready(f_w_ready), .w_data(f_w_data), .w_last(f_w_last),
        .b_valid(f_b_valid), .b_ready(f_b_ready), .b_id(f_b_id), .b_resp(f_b_resp), .b_user(f_b_user),
        .pw_valid(lk_valid), .pw_page, .pw_tag, .pw_hit, .pw_part, .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data,
        .inv_valid, .inv_page, .inv_block, .wr_busy, .rd_lat, .rd_pend,
        .wb_valid, .wb_ready, .wb_op, .wb_block, .wb_page, .wa_valid, .wa_status, .wa_info, .wa_phys, .wa_erase, .wa_next,
        .er_valid, .er_ready, .er_plane, .er_phys, .ed_valid, .ed_plane, .ed_fail, .ib_valid, .ib_ready, .ib_block,
        .lp_req, .lp_plane, .lp_gnt, .wc_valid, .wc_ready, .wc_op, .wc_plane, .wc_row, .wi_valid, .wi_plane, .wi_beat, .wi_data,
        .np_idle(np_idle_o), .np_fail(l_np_fail), .we_valid, .we_ready, .we_event, .st_units, .st_pages, .st_erases);

    // ------------------------------------------------------------ block management
    hbf_blk #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES)) u_blk (
        .clk, .rst_n, .idle(blk_idle), .cfg_wls, .cfg_keep, .cfg_rd_limit, .cfg_lost_limit,
        .lk_valid, .lk_block, .lk_retired, .lk_over, .lk_blank, .ue_valid, .ue_page, .ue_retire,
        .mp_valid, .mp_block, .mp_page, .mr_phys, .ev_valid, .ev_ready, .ev_block, .ev_phys,
        .wb_valid, .wb_ready, .wb_op, .wb_block, .wb_page, .wa_valid, .wa_status, .wa_info, .wa_phys, .wa_erase, .wa_next,
        .er_valid, .er_ready, .er_plane, .er_phys, .ed_valid, .ed_plane, .ed_fail, .ib_valid, .ib_ready, .ib_block,
        .ad_valid, .ad_ready, .ad_op, .ad_a, .ad_b, .ad_zones, .ad_done, .ad_dop, .ad_status, .ad_busy, .ad_left, .ad_stop(stop_req),
        .bm_req, .bm_idx, .bm_ack, .bm_data, .bq_req, .bq_block, .bq_ack, .bq_map, .bq_phy,
        .own, .tb_valid, .tb_ready, .tb_we, .tb_sel, .tb_addr, .tb_wdata, .tb_rvalid, .tb_rdata, .walk, .walk_done, .tab_dirty,
        .lv_valid, .lv_ready, .lv_event, .st_pec_sum, .st_pec_max, .st_avg, .st_retired, .st_bad, .st_spare_min);

    // ------------------------------------------------------------ start and stop
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) quiet <= 1'b0;
        else        quiet <= fl_idle && rd_idle && wr_idle && blk_idle && cmd_idle;
    hbf_boot #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES)) u_boot (
        .clk, .rst_n, .cold, .tables_ok, .stop_req, .quiet, .own, .run, .shst, .fatal, .tab_dirty, .st_start, .st_copy, .st_safe,
        .cfg_max_lvl, .tb_valid, .tb_ready, .tb_we, .tb_sel, .tb_addr, .tb_wdata, .tb_rvalid, .tb_rdata, .walk, .walk_done,
        .bc_valid, .bc_ready, .bc_op, .bc_plane, .bc_row, .bc_lvl, .bd_valid, .bd_plane, .bd_beat, .bd_free,
        .nq_valid(l_nq_valid), .nq_data(l_nq_data), .bi_valid, .bi_ready, .bi_plane, .bi_beat, .bi_data,
        .np_idle(np_idle_o), .np_data(l_np_data), .np_fail(l_np_fail), .nr_ready(l_nr_ready),
        .lp_req, .lp_plane, .lp_gnt, .be_valid, .be_ready, .be_event);

    // ------------------------------------------------------------ heat, log
    hbf_therm u_therm (
        .clk, .rst_n, .cold(first), .armed(run || fatal), .tj, .cfg_tttemp, .cfg_shut, .cfg_period, .cfg_step, .cfg_prop,
        .cfg_gap_min, .cfg_gap_max, .cfg_max_prog, .thr_gap, .thr_max_prog, .light, .severe, .cattrip, .shutdown,
        .ces, .ces_clr, .st_tj, .st_share, .he_valid, .he_ready, .he_event);
    hbf_log #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) u_log (
        .clk, .rst_n, .cold(first), .pe_valid, .pe_page, .pe_lvl, .pe_ncorr, .pe_uecc, .pe_erased,
        .we_valid, .we_ready, .we_event, .lv_valid, .lv_ready, .lv_event, .be_valid, .be_ready, .be_event,
        .he_valid, .he_ready, .he_event, .lk_event_valid, .lk_event_code, .lk_stat,
        .run, .en, .fatal, .shst, .st_start, .st_copy, .light, .severe, .shutdown, .ces, .st_tj, .st_share,
        .st_units, .st_pages, .st_erases, .st_pec_sum, .st_pec_max, .st_avg, .st_retired, .st_bad, .st_spare_min, .ad_busy, .ad_left,
        .cfg_max_lvl, .cfg_cecc_thr, .lg_req, .lg_page, .lg_beat, .lg_ack, .lg_data, .lg_none, .lg_grade, .lg_interval,
        .lg_snap, .lg_forget, .lg_kind, .lg_cause, .lg_count, .lm_we, .lm_waddr, .lm_wdata, .lm_re, .lm_raddr, .lm_rdata);
    ram_1r1w #(.AW(8), .DW(128)) u_log_ram (
        .clk, .we(lm_we), .waddr(lm_waddr), .wdata(lm_wdata), .re(lm_re), .raddr(lm_raddr), .rdata(lm_rdata));

    // ------------------------------------------------------------ core dies
    hbf_cmd #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) u_cmd (
        .clk, .rst_n, .own, .idle(cmd_idle),
        .rc_valid, .rc_ready, .rc_op, .rc_plane, .rc_row, .rc_lvl, .rd_valid, .rd_plane, .rd_beat, .rd_free,
        .wc_valid, .wc_ready, .wc_op, .wc_plane, .wc_row, .wi_valid, .wi_plane, .wi_beat, .wi_data,
        .bc_valid, .bc_ready, .bc_op, .bc_plane, .bc_row, .bc_lvl, .bd_valid, .bd_plane, .bd_beat, .bd_free,
        .bi_valid, .bi_ready, .bi_plane, .bi_beat, .bi_data,
        .mp_valid, .mp_block, .mp_page, .mr_phys, .ev_valid, .ev_ready, .ev_block, .ev_phys,
        .nc_valid(l_nc_valid), .nc_ready(l_nc_ready), .nc_op(l_nc_op), .nc_plane(l_nc_plane), .nc_row(l_nc_row), .nc_lvl(l_nc_lvl),
        .nd_valid(l_nd_valid), .nd_plane(l_nd_plane), .nd_beat(l_nd_beat), .nd_free(l_nd_free),
        .ni_valid(l_ni_valid), .ni_plane(l_ni_plane), .ni_beat(l_ni_beat), .ni_data(l_ni_data),
        .np_idle(l_np_idle), .np_idle_o);
    hbf_pins #(.PL_LG(PL_LG), .ROW_W(ROW_W), .DAT_W(2*CW_W), .STAGES(STAGES)) u_pins (
        .clk, .rst_n, .l_nc_valid, .l_nc_ready, .l_nc_op, .l_nc_plane, .l_nc_row, .l_nc_lvl, .l_nr_ready, .l_np_data, .l_np_idle,
        .l_np_fail, .l_nd_valid, .l_nd_plane, .l_nd_beat, .l_nd_free, .l_nq_valid, .l_nq_data, .l_ni_valid, .l_ni_plane, .l_ni_beat,
        .l_ni_data, .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .nr_ready, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data);
endmodule
`default_nettype wire
