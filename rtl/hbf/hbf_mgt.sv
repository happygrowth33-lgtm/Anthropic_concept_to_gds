// hbf_mgt: the management of a channel as one piece of the layout: settings and ADMIN commands (hbf_csr), log with its memory
// (hbf_log), heat (hbf_therm). What is a function stands in these three; in here are wires and registers at the pins:
//   events with valid and ready  one stage each, both directions out of a register (hbf_way_vr)
//   pulses, slow levels          one register
//   counters of the link         come as one word per cycle with their number and are put together again here
// The link to hbf_route (m_*) and the requests have their registers in hbf_csr.
`default_nettype none
module hbf_mgt
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int ZB_LG  = 1,
    // times, see hbf_csr and hbf_log; other values only in tests
    parameter int RST_GAP = 1024,
    parameter int TMO_LG  = 16,
    parameter int ASK_LG  = 20,
    parameter int OLD_LG  = 22,
    parameter int RUN_LG  = 26,
    parameter int US_NS   = 1000,
    parameter int S_US    = 1_000_000
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         cold,           // steady after a reset: the first one since power-up

    // hbf_route: serial link, see hbf_adm_rt, and states. The same number of registers in all wires of a direction
    input  wire                         m_dn_v,
    input  wire  [1:0]                  m_dn_kind,
    input  wire  [1:0]                  m_dn_port,
    input  wire  [31:0]                 m_dn_d,
    input  wire  [3:0]                  m_w_new,
    input  wire  [3:0]                  m_r_free,
    input  wire  [3:0]                  m_b_free,
    input  wire                         flushing,
    input  wire                         ad_wait,
    input  wire                         cfg_free,
    output logic                        m_up_v,
    output logic                        m_up_kind,
    output logic [1:0]                  m_up_port,
    output logic [31:0]                 m_up_d,
    output logic [3:0]                  m_ar_free,
    output logic [3:0]                  m_aw_free,
    output logic [3:0]                  m_w_go,
    output logic                        cfg_ask,
    output logic                        rd_hold,        // levels, any number of registers up to 7
    input  wire                         rd_none,
    input  wire                         rd_idle,        // hbf_rd_core
    output logic                        en,
    output logic                        stop_req,
    output logic                        severe,

    // top of the strip
    input  wire  [2:0]                  lk_idx,         // counters of the link: word lk_idx, another one every cycle
    input  wire  [31:0]                 lk_word,
    input  wire                         lk_event_valid, // one cycle each
    input  wire  [3:0]                  lk_event_code,
    output logic                        ao_valid,       // stands until ao_ack
    output logic                        ao_we,
    output logic [11:0]                 ao_addr,
    output logic [31:0]                 ao_wdata,
    input  wire                         ao_ack,
    input  wire  [31:0]                 ao_rdata,
    input  wire                         sb_valid,       // stands until sb_ack
    input  wire                         sb_we,
    input  wire                         sb_mmio,
    input  wire  [19:0]                 sb_addr,
    input  wire  [31:0]                 sb_wdata,
    output logic                        sb_ack,
    output logic                        sb_err,
    output logic [31:0]                 sb_rdata,
    output logic                        irq,
    output logic                        rst_req,
    output logic [1:0]                  rst_type,
    input  wire  [7:0]                  tj,             // may come from another clock domain
    output logic                        cattrip,
    output logic                        light,
    output logic                        shutdown,

    // hbf_rd_core
    output logic                        cfg_retry_host,
    output logic [2:0]                  cfg_max_lvl,
    output logic [2:0]                  cfg_cecc_thr,
    output logic [15:0]                 cfg_batch_wait,
    output logic [15:0]                 thr_gap,
    input  wire  [1:0]                  pe_valid,
    input  wire  [1:0][PAGE_W-1:0]      pe_page,
    input  wire  [1:0][2:0]             pe_lvl,
    input  wire  [1:0][2:0]             pe_ncorr,
    input  wire  [1:0]                  pe_uecc,
    input  wire  [1:0]                  pe_erased,

    // write path
    output logic [7:0]                  cfg_max_units,
    output logic [31:0]                 cfg_t_collect,
    output logic [7:0]                  cfg_max_erase,
    output logic [7:0]                  thr_max_prog,
    input  wire  [31:0]                 st_units,
    input  wire  [31:0]                 st_pages,
    input  wire  [31:0]                 st_erases,
    input  wire                         we_valid,
    output logic                        we_ready,
    input  wire  event_t                we_event,

    // hbf_blk
    output logic [1:0]                  cfg_wls,
    output logic                        cfg_keep,
    output logic [RDC_W-1:0]            cfg_rd_limit,
    output logic [1:0]                  cfg_lost_limit,
    output logic                        ad_valid,
    input  wire                         ad_ready,
    output logic [1:0]                  ad_op,
    output logic [ZN_W-1:0]             ad_a,
    output logic [ZN_W-1:0]             ad_b,
    output logic [ZONES-1:0]            ad_zones,
    input  wire                         ad_done,
    input  wire  [1:0]                  ad_dop,
    input  wire  [3:0]                  ad_status,
    input  wire                         ad_busy,
    input  wire  [15:0]                 ad_left,
    output logic                        bm_req,
    output logic [7:0]                  bm_idx,
    input  wire                         bm_ack,
    input  wire  [511:0]                bm_data,
    output logic                        bq_req,
    output logic [LB_W+PL_LG-1:0]       bq_block,
    input  wire                         bq_ack,
    input  wire  map_t                  bq_map,
    input  wire  phy_t                  bq_phy,
    input  wire  [31:0]                 st_pec_sum,
    input  wire  [15:0]                 st_pec_max,
    input  wire  [31:0]                 st_avg,
    input  wire  [15:0]                 st_retired,
    input  wire  [15:0]                 st_bad,
    input  wire  [2:0]                  st_spare_min,
    input  wire                         lv_valid,
    output logic                        lv_ready,
    input  wire  event_t                lv_event,

    // hbf_boot
    input  wire                         run,
    input  wire                         fatal,
    input  wire  [1:0]                  shst,
    input  wire                         st_safe,
    input  wire  [2:0]                  st_start,
    input  wire  [31:0]                 st_copy,
    input  wire                         be_valid,
    output logic                        be_ready,
    input  wire  event_t                be_event
);
    // ------------------------------------------------------------ registers at the pins
    logic                   p_ev, none_q, idle_q, safe_q;
    logic [3:0]             p_ev_code;
    logic [1:0]             p_pe, p_uecc, p_erased;
    logic [1:0][PAGE_W-1:0] p_page;
    logic [1:0][2:0]        p_lvl, p_ncorr;
    logic [2:0]             lk_i;
    logic [31:0]            lk_w;
    logic [7:0][31:0]       lk_stat;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {p_ev, p_pe, none_q, idle_q, safe_q} <= '0;
        else        {p_ev, p_pe, none_q, idle_q, safe_q} <= {lk_event_valid, pe_valid, rd_none, rd_idle, st_safe};
    always_ff @(posedge clk) begin
        p_ev_code                                  <= lk_event_code;
        {p_page, p_lvl, p_ncorr, p_uecc, p_erased} <= {pe_page, pe_lvl, pe_ncorr, pe_uecc, pe_erased};
        {lk_i, lk_w}                               <= {lk_idx, lk_word};
        lk_stat[lk_i]                              <= lk_w;
    end

    logic [2:0]             ev_v, ev_r;                 // 0 write path, 1 block management, 2 start
    event_t [2:0]           ev;
    hbf_way_vr #(.W($bits(event_t))) u_we (.clk, .rst_n, .i_valid(we_valid), .i_ready(we_ready), .i_data(we_event), .o_valid(ev_v[0]), .o_ready(ev_r[0]), .o_data(ev[0]));
    hbf_way_vr #(.W($bits(event_t))) u_lv (.clk, .rst_n, .i_valid(lv_valid), .i_ready(lv_ready), .i_data(lv_event), .o_valid(ev_v[1]), .o_ready(ev_r[1]), .o_data(ev[1]));
    hbf_way_vr #(.W($bits(event_t))) u_be (.clk, .rst_n, .i_valid(be_valid), .i_ready(be_ready), .i_data(be_event), .o_valid(ev_v[2]), .o_ready(ev_r[2]), .o_data(ev[2]));

    // ------------------------------------------------------------ settings
    logic [23:0]            cfg_tttemp, cfg_period;
    logic [15:0]            cfg_gap_min, cfg_gap_max, st_share, lg_interval;
    logic [7:0]             cfg_shut, cfg_step, cfg_prop, cfg_max_prog, st_tj, lm_waddr, lm_raddr;
    logic                   ces, ces_clr, lg_req, lg_ack, lg_none, lg_snap, lg_forget, he_valid, he_ready, lm_we, lm_re;
    logic [2:0]             lg_page;
    logic [5:0]             lg_beat;
    logic [511:0]           lg_data;
    logic [1:0]             lg_grade;
    logic [10:0]            lg_kind;
    logic [14:0]            lg_cause;
    logic [4:0][31:0]       lg_count;
    event_t                 he_event;
    logic [127:0]           lm_wdata, lm_rdata;
    hbf_csr #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .ZB_LG(ZB_LG), .RST_GAP(RST_GAP), .TMO_LG(TMO_LG), .ASK_LG(ASK_LG),
              .OLD_LG(OLD_LG), .RUN_LG(RUN_LG)) u_csr (
        .clk, .rst_n, .cold, .flushing, .ad_wait, .cfg_ask, .cfg_free, .rd_hold, .rd_none(none_q), .rd_idle(idle_q),
        .m_dn_v, .m_dn_kind, .m_dn_port, .m_dn_d, .m_w_new, .m_r_free, .m_b_free, .m_up_v, .m_up_kind, .m_up_port, .m_up_d,
        .m_ar_free, .m_aw_free, .m_w_go,
        .ao_valid, .ao_ack, .ao_we, .ao_addr, .ao_wdata, .ao_rdata,
        .sb_valid, .sb_ack, .sb_we, .sb_mmio, .sb_addr, .sb_wdata, .sb_rdata, .sb_err,
        .rst_req, .rst_type, .en, .stop_req, .run, .shst, .fatal, .lk_stat, .st_start, .st_copy, .st_safe(safe_q), .irq, .lockout(),
        .cfg_retry_host, .cfg_max_lvl, .cfg_cecc_thr, .cfg_batch_wait, .cfg_max_units, .cfg_t_collect, .cfg_max_erase,
        .cfg_wls, .cfg_keep, .cfg_rd_limit, .cfg_lost_limit,
        .cfg_tttemp, .cfg_shut, .cfg_period, .cfg_step, .cfg_prop, .cfg_gap_min, .cfg_gap_max, .cfg_max_prog,
        .light, .severe, .shutdown, .ces, .ces_clr, .st_tj, .st_share,
        .ad_valid, .ad_ready, .ad_op, .ad_a, .ad_b, .ad_zones, .ad_done, .ad_dop, .ad_status, .ad_left,
        .bm_req, .bm_idx, .bm_ack, .bm_data, .bq_req, .bq_block, .bq_ack, .bq_map, .bq_phy,
        .st_pec_max, .st_avg, .st_retired, .st_bad, .st_spare_min,
        .lg_req, .lg_page, .lg_beat, .lg_ack, .lg_data, .lg_none, .lg_grade, .lg_interval, .lg_snap, .lg_forget, .lg_kind,
        .lg_cause, .lg_count);

    // ------------------------------------------------------------ heat
    hbf_therm u_therm (
        .clk, .rst_n, .cold, .armed(run || fatal), .tj, .cfg_tttemp, .cfg_shut, .cfg_period, .cfg_step, .cfg_prop,
        .cfg_gap_min, .cfg_gap_max, .cfg_max_prog, .thr_gap, .thr_max_prog, .light, .severe, .cattrip, .shutdown,
        .ces, .ces_clr, .st_tj, .st_share, .he_valid, .he_ready, .he_event);

    // ------------------------------------------------------------ log
    hbf_log #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .US_NS(US_NS), .S_US(S_US)) u_log (
        .clk, .rst_n, .cold, .pe_valid(p_pe), .pe_page(p_page), .pe_lvl(p_lvl), .pe_ncorr(p_ncorr), .pe_uecc(p_uecc), .pe_erased(p_erased),
        .we_valid(ev_v[0]), .we_ready(ev_r[0]), .we_event(ev[0]), .lv_valid(ev_v[1]), .lv_ready(ev_r[1]), .lv_event(ev[1]),
        .be_valid(ev_v[2]), .be_ready(ev_r[2]), .be_event(ev[2]),
        .he_valid, .he_ready, .he_event, .lk_event_valid(p_ev), .lk_event_code(p_ev_code), .lk_stat,
        .run, .en, .fatal, .shst, .st_start, .st_copy, .light, .severe, .shutdown, .ces, .st_tj, .st_share,
        .st_units, .st_pages, .st_erases, .st_pec_sum, .st_pec_max, .st_avg, .st_retired, .st_bad, .st_spare_min, .ad_busy, .ad_left,
        .cfg_max_lvl, .cfg_cecc_thr, .lg_req, .lg_page, .lg_beat, .lg_ack, .lg_data, .lg_none, .lg_grade, .lg_interval,
        .lg_snap, .lg_forget, .lg_kind, .lg_cause, .lg_count, .lm_we, .lm_waddr, .lm_wdata, .lm_re, .lm_raddr, .lm_rdata);
    ram_1r1w #(.AW(8), .DW(128)) u_log_ram (.clk, .we(lm_we), .waddr(lm_waddr), .wdata(lm_wdata), .re(lm_re), .raddr(lm_raddr), .rdata(lm_rdata));
endmodule
`default_nettype wire
