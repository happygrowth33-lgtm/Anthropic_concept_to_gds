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
endmodule
`default_nettype wire
