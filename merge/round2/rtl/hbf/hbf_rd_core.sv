// hbf_rd_core: read path of the HBF base die for one host channel of 32 GiB.
//
//   4 x AXI read ports                                              2 x core-die channel
//   hbf_rd_port 0..3 -- questions --> hbf_rd_dir 0..3 --> hbf_rd_sense --> SENSE commands
//        |   ^            (hbf_rd_xbar)   |      ^               (throttling, look-ups, counters)
//        |   |                            v      |
//        |   +---- page buffers 0..3 <-- hbf_rd_fill 0..1 <-- 2 decoders each <-- 128 bytes per ns
//        +-------- beats, 64 bytes per ns and port
//
// Planes fall into four groups by plane[1:0]; group g has its own directory and its own
// page buffers and sits on core-die channel g[0]. Pages that are interleaved over the four
// ports in steps of 4 KiB keep port and group together, so nothing is shared on that path.
//
// This is the wrapper with the memories; the units inside are what gets hardened:
//   8 x (planes * 16) x 514   page buffers, two pages per plane, even and odd beats apart
//   4 x (planes * 32) x 27    commands that wait for a page
//   8 x 512 x 32              which AXI IDs are in use, written with bit enables
//
// What the core dies must keep to: np_idle of a plane is low for at least one cycle after a
// SENSE was taken, np_data for at least one cycle between two pages. Registers on the way do no harm.
//
// What the write path must keep to: to use a plane raise wr_busy, wait 8 cycles (4 without the
// registers of the layout), then until rd_lat of the plane is low. From then on reads start no sense there and leave the latches
// alone, until wr_busy falls again. Whoever needs older reads to finish first waits for
// rd_pend before that. inv_* takes a page out of the cache, or with inv_block every page of its block: it
// has to come after the last moment at which the old contents could still be sensed. Reads under way keep
// the old data.
// For a page with pw_hit = 1 nothing is sensed, all its beats get 0xA. With pw_part = 1 as well, 32 pairs of
// beats have to follow on fw_* for the page buffer pw_tag; only those without fw_there get 0xA (5.4.3).
// lk_*, pw_hit and pw_part answer LK_LAT cycles after lk_valid at the pins. ue_retire is looked at only with UE_RET = 1:
// since hbf_blk never gives a block up for a read (07:15), the layout leaves it out (no 0x8 for reads).
// bq_sel / bq_data: hbf_boot reads the last beat of a core-die channel, 72 bits at a time, two cycles after bq_sel;
// while bq_own = 1 the core dies belong to hbf_boot and nothing that arrives counts here.
//
// Layout (floor plan of the core, from the top): small memories, 4 ports, crossbar and look-ups, 4 directories,
// the field of 32 page-buffer memories (groups 0, 1 above its middle, 2, 3 below), fills and senses, 4 decoders,
// the registers of nq_data. The parameters below put registers on every way that crosses the field (1.3 mm).
`default_nettype none
// In the layout ports, directories and decoders are macros of one size (PL_LG 7, XD 3; PL_LG 7, NP_Q 0, LAT_Q 0; TAG_W 7,
// as the defaults of this module want them) and know no parameters.
`ifdef SYNTHESIS
`define RD_MACRO(p)
`else
`define RD_MACRO(p) #p
`endif
module hbf_rd_core
    import hbf_pkg::*;
#(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes that sense independently, 4..8
    parameter int BLK_LG = 10,                  // pages of a plane that are erased together, 4 MiB
    parameter int LST_LG = PL_LG - 1,           // 2**LST_LG lists of 64 waiting commands per port
    parameter bit SCR    = 1,                   // the data in the array are scrambled with hbf_scr
    // registers of the layout; in brackets the timing of the first version (the tests take both)
    parameter int XD     = 3,                   // (0) cycles more for a beat on its way through the field
    parameter int XQ_LO  = 1,                   // (0) of these behind the memories of groups 2 and 3
    parameter int CH_D   = 1,                   // (0) registers between the directories at the top and fills, senses at the bottom
    parameter bit W_UP   = 1,                   // (0) a register from a fill to the page buffers of groups 0 and 1
    parameter bit PIN_R  = 1,                   // (0) a register at the pins of the flat logic (not lk_*, pw_*, fw_*, nc_*, nd_*, nq_*)
    parameter int RST_D  = 4,                   // (0) cycles from the release of rst_n to that of every unit, the same everywhere
    parameter int LK_LAT = 4,                   // (1) cycles from lk_valid at the pins to lk_*, pw_hit, pw_part at the pins
    parameter bit UE_RET = 0                    // (1) look at ue_retire, one cycle after ue_valid at the pins (needs CH_D = PIN_R = 0)
) (
    input  wire                             clk,
    input  wire                             rst_n,

    // settings, steady while commands are under way
    input  wire                             cfg_retry_host, // a failed read is repeated by 1: the host, 0: the base die
    input  wire  [2:0]                      cfg_max_lvl,    // last read-retry stage
    input  wire  [2:0]                      cfg_cecc_thr,   // corrected cells in 64 bytes that mean "refresh", 7: never
    input  wire  [15:0]                     cfg_batch_wait, // cycles a read without batch hint may wait for others
    input  wire  [15:0]                     cfg_thr_gap,    // light throttling: cycles between two senses
    input  wire                             thr_severe,     // severe throttling
    output logic                            idle,

    // host, four AXI read ports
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

    // read counters and retired blocks: question, answer LK_LAT cycles later
    output logic                            lk_valid,
    output logic [PAGE_W-BLK_LG-1:0]        lk_block,       // {row / block size, plane}
    input  wire                             lk_retired,
    input  wire                             lk_over,        // read more often than the threshold: 0x5 with good data
    input  wire                             lk_blank,       // nothing in it: 0x7 without a sense
    // uncorrectable at the last stage: is the block given up? answer one cycle later
    output logic [1:0]                      ue_valid,
    output logic [1:0][PAGE_W-1:0]          ue_page,
    input  wire  [1:0]                      ue_retire,
    // every page that arrived, for the logs
    output logic [1:0]                      pe_valid,
    output logic [1:0][PAGE_W-1:0]          pe_page,
    output logic [1:0][2:0]                 pe_lvl,
    output logic [1:0][2:0]                 pe_ncorr,
    output logic [1:0]                      pe_uecc,
    output logic [1:0]                      pe_erased,
    // write path
    output logic [PAGE_W-1:0]               pw_page,        // asked together with lk_block
    output logic [PL_LG:0]                  pw_tag,         // the page buffer that waits for it
    input  wire                             pw_hit,         // one cycle later: a write to it is not finished,
    input  wire                             pw_part,        // and the pieces that are there come on fw_*
    input  wire                             fw_valid,       // stays until fw_ready
    output logic                            fw_ready,
    input  wire  [PL_LG:0]                  fw_tag,
    input  wire  [4:0]                      fw_pair,
    input  wire  [1:0]                      fw_there,       // even beat, odd beat
    input  wire  [1:0][511:0]               fw_data,        // not scrambled
    input  wire                             inv_valid,      // forget the copy of inv_page,
    input  wire  [PAGE_W-1:0]               inv_page,
    input  wire                             inv_block,      // or of every page of its block
    input  wire  [(1<<PL_LG)-1:0]           wr_busy,
    output logic [(1<<PL_LG)-1:0]           rd_pend,
    output logic [(1<<PL_LG)-1:0]           rd_lat,

    // core dies, two channels, plane p on channel p[0]
    output logic [1:0]                      nc_valid,
    input  wire  [1:0]                      nc_ready,
    output logic [1:0][2:0]                 nc_op,
    output logic [1:0][PL_LG-1:0]           nc_plane,
    output logic [1:0][PAGE_W-PL_LG-1:0]    nc_row,
    output logic [1:0][2:0]                 nc_lvl,
    input  wire  [(1<<PL_LG)-1:0]           np_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    output logic [1:0]                      nd_valid,
    output logic [1:0][PL_LG-1:0]           nd_plane,
    output logic [1:0][4:0]                 nd_beat,
    output logic [1:0]                      nd_free,
    input  wire  [1:0]                      nq_valid,
    input  wire  [1:0][2*CW_W-1:0]          nq_data,
    // hbf_boot: the core dies are its own; it reads the last beat of a channel through here
    input  wire                             bq_own,
    input  wire  [4:0]                      bq_sel,         // {channel, piece of 72 bits}
    output logic [71:0]                     bq_data
);
    localparam int NP    = 1 << (PL_LG - 2);    // planes of a group
    localparam int NPL   = 1 << PL_LG;          // planes of the channel
    localparam int ROW_W = PAGE_W - PL_LG;
    localparam int TAG_W = 7;                   // four pages of 32 pairs under way per core-die channel
    localparam int LS_W  = ID_W + 1 + 2*BEAT_W;
    localparam int PR    = PIN_R ? 1 : 0;       // registers at a pin
    localparam bit NP_Q  = !(PIN_R && CH_D > 0);// the directories put np_*, wr_busy through a register of their own
    localparam bit LAT_Q = !(PIN_R && CH_D > 0);// and rd_lat, rd_pend: in the layout they get CH_D + 1 on the way, as a sense
    typedef logic [PL_LG-2:0] b_t;              // page buffer of a group: {plane in the group, entry}

`ifndef SYNTHESIS
    initial assert (RST_D == 0 || RST_D >= 3) else $error("RST_D is 0 or at least 3");
    initial assert (!UE_RET || (CH_D == 0 && !PIN_R)) else $error("ue_retire needs the timing of the first version");
`endif

    // ------------------------------------------------------------ reset
    // Down at once everywhere with rst_n; up again RST_D cycles later, in the same cycle in the three regions of the
    // layout (top: ports, crossbar, directories, look-ups; the middle of the field; bottom: fills, senses, decoders).
    // Two registers at the pin, then RST_D - 2 for each region, which take the released level as data: how late rst_n
    // itself arrives there does not matter (no timing from rst_n in the layout).
    /* verilator lint_off SYNCASYNCNET */       // in the simulation they follow rst_n (below), and the checks of the units read them
    logic rs_top, rs_mid, rs_bot, rs_port, rs_dir, rs_dec;  // the last three: macros, which need a part of the cycle inside
    /* verilator lint_on SYNCASYNCNET */
    if (RST_D == 0) begin : rs_none
        assign {rs_port, rs_dir, rs_dec, rs_top, rs_mid, rs_bot} = {6{rst_n}};
    end else begin : rs_sync
        logic [1:0]                         at_pin;
        logic [5:0]                         rs;     // a chain for each, each a module of its own
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) at_pin <= '0;
            else        at_pin <= {at_pin[0], 1'b1};
        for (genvar k = 0; k < 6; k++) begin : region
            hbf_rd_own #(.W(1), .N(RST_D - 2)) u_rs (.clk, .rst_n, .d(at_pin[1]), .q(rs[k]));
        end
`ifdef SYNTHESIS
        assign {rs_port, rs_dir, rs_dec, rs_top, rs_mid, rs_bot} = rs;
`else   // A simulation starts with random contents, and a reset that is low from the start has no edge to clear them before the first clock; in the circuit the level does.
        assign {rs_port, rs_dir, rs_dec, rs_top, rs_mid, rs_bot} = rs & {6{rst_n}};
`endif
    end

    // ------------------------------------------------------------ wires between the units
    logic                       refuse, gather, go_all;
    logic [3:0]                 p_idle;
    logic [3:0]                 lq_valid, lq_ready, lq_batch, lr_valid, lr_ok, lr_e;
    logic [3:0][PAGE_W-1:0]     lq_page;
    logic [3:0][2:0]            lq_stage;
    logic [3:0]                 bq_valid, bq_ready, bq_last;
    logic [3:0][PL_LG:0]        bq_b;
    logic [3:0][BEAT_W-1:0]     bq_beat;
    logic [3:0][511:0]          bd_data;
    logic [3:0][1:0]            bd_st;
    logic [3:0][6:0]            bd_info;

    logic [3:0]                 l1_valid, l1_inv, l1_blk, l1_batch, la_valid, la_ok, la_e, lr_void;
    logic [3:0][1:0]            l1_port, la_port;
    logic [3:0][PAGE_W-3:0]     l1_page;
    logic [3:0][2:0]            l1_stage;
    logic [3:0][1:0]            pb_re;
    logic [3:0][PL_LG+3:0]      pb_raddr;
    logic [3:0][1:0][513:0]     pb_rdata;
    logic [3:0]                 g1_valid, g1_last;
    b_t   [3:0]                 g1_b;
    logic [3:0][6:0]            g2_info;

    logic [3:0]                 any_held, ev_batch;
    logic [3:0]                 ck_valid, ck_take, kr_valid;
    b_t   [3:0]                 ck_b, sn_b, xf_b;
    logic [3:0][ROW_W-1:0]      ck_row, sn_row, xf_row;
    b_t                         kr_b;
    logic [3:0]                 sn_valid, sn_take, xf_valid, xf_take;
    logic [3:0][2:0]            sn_lvl, xf_lvl;

    logic [1:0][1:0]            fe_valid, fn_valid, dd_valid;
    b_t   [1:0]                 fe_b, fn_b, dd_b;
    logic [1:0][4:0]            fe_pair, fn_pair;
    logic [1:0]                 fe_bad, fe_copy, fn_bad, fn_copy, cp_take;
    logic [1:0][1:0][513:0]     fe_data;

    logic [3:0][2*NP-1:0]       pgo;

    assign nc_op    = {2{OP_SENSE}};
    assign fw_ready = |cp_take;

    // ------------------------------------------------------------ registers at the pins
    // the settings and levels of the right edge (top), and those of the lower edge
    logic                   t_retry_host, t_severe, t_inv_valid, t_inv_block;
    logic [2:0]             t_max_lvl, t_cecc_thr;
    logic [15:0]            t_batch_wait, t_thr_gap;
    logic [PAGE_W-1:0]      t_inv_page;
    logic [NPL-1:0]         b_np_idle, b_np_data, b_wr_busy, d_rd_lat, d_rd_lat_dn, d_rd_pend, d_rd_pend_dn;
    logic                   d_idle, b_own;
    logic [4:0]             b_sel;
    hbf_rd_pipe #(.W(1 + 3 + 3 + 16 + 16 + 1), .N(PR)) u_pr_cfg (.clk, .rst_n(rs_top),
        .i({cfg_retry_host, cfg_max_lvl, cfg_cecc_thr, cfg_batch_wait, cfg_thr_gap, thr_severe}),
        .o({t_retry_host, t_max_lvl, t_cecc_thr, t_batch_wait, t_thr_gap, t_severe}));
    hbf_rd_pipe #(.W(1), .N(PR)) u_pr_inv_v (.clk, .rst_n(rs_top), .i(inv_valid), .o(t_inv_valid));
    hbf_rd_pipe #(.W(PAGE_W + 1), .N(PR), .R(0)) u_pr_inv (.clk, .rst_n(rs_top), .i({inv_page, inv_block}), .o({t_inv_page, t_inv_block}));
    hbf_rd_pipe #(.W(1), .N(PR)) u_pr_idle (.clk, .rst_n(rs_top), .i(d_idle), .o(idle));
    hbf_rd_pipe #(.W(3*NPL + 1), .N(PR)) u_pr_np (.clk, .rst_n(rs_bot), .i({np_idle, np_data, wr_busy, bq_own}),
        .o({b_np_idle, b_np_data, b_wr_busy, b_own}));
    hbf_rd_pipe #(.W(2*NPL), .N(PR)) u_pr_lat (.clk, .rst_n(rs_bot), .i({d_rd_lat_dn, d_rd_pend_dn}), .o({rd_lat, rd_pend}));
    hbf_rd_pipe #(.W(5), .N(PR), .R(0)) u_pr_sel (.clk, .rst_n(rs_bot), .i(bq_sel), .o(b_sel));

    // ------------------------------------------------------------ ways across the field (CH_D registers, middle)
    // down: offers of the directories, rd_lat and rd_pend (their pins are at the lower right, next to hbf_dat), settings of the bottom
    logic [3:0]             m_sn_valid, m_xf_valid;
    b_t   [3:0]             m_sn_b, m_xf_b;
    logic [3:0][ROW_W-1:0]  m_sn_row, m_xf_row;
    logic [3:0][2:0]        m_sn_lvl, m_xf_lvl;
    logic [2:0]             m_max_lvl, m_cecc_thr;
    logic [15:0]            m_thr_gap;
    hbf_rd_pipe #(.W(8 + 2*NPL), .N(CH_D)) u_ch_dn_v (.clk, .rst_n(rs_mid), .i({sn_valid, xf_valid, d_rd_lat, d_rd_pend}),
        .o({m_sn_valid, m_xf_valid, d_rd_lat_dn, d_rd_pend_dn}));
    hbf_rd_pipe #(.W(2*$bits(m_sn_b) + 2*$bits(m_sn_row) + 2*$bits(m_sn_lvl) + 22), .N(CH_D), .R(0)) u_ch_dn (.clk, .rst_n(rs_mid),
        .i({sn_b, sn_row, sn_lvl, xf_b, xf_row, xf_lvl, t_max_lvl, t_cecc_thr, t_thr_gap}),
        .o({m_sn_b, m_sn_row, m_sn_lvl, m_xf_b, m_xf_row, m_xf_lvl, m_max_lvl, m_cecc_thr, m_thr_gap}));
    // up: takes, the note of what was written (one cycle early, so that it meets the write at the bottom), the core dies,
    // wr_busy, and what goes out at the right edge above
    logic [3:0]             m_sn_take, m_xf_take;
    logic [1:0][1:0]        dn_valid;
    b_t   [1:0]             dn_b;
    logic [1:0]             dn_last, dn_bad, dn_copy;
    logic [NPL-1:0]         m_np_idle, m_np_data, m_wr_busy;
    logic [1:0]             f_ue_valid, f_pe_valid, m_ue_valid, m_pe_valid;
    logic [1:0][PAGE_W-1:0] f_ue_page, f_pe_page, m_ue_page, m_pe_page;
    logic [1:0][2:0]        f_pe_lvl, f_pe_ncorr, m_pe_lvl, m_pe_ncorr;
    logic [1:0]             f_pe_uecc, f_pe_erased, m_pe_uecc, m_pe_erased;
    hbf_rd_pipe #(.W(8), .N(CH_D)) u_ch_up_t (.clk, .rst_n(rs_mid), .i({sn_take, xf_take}), .o({m_sn_take, m_xf_take}));
    if (CH_D == 0) begin : note_now
        assign {dn_valid, dn_b, dn_last, dn_bad, dn_copy} = {fe_valid, fe_b, &fe_pair[1], &fe_pair[0], fe_bad, fe_copy};
    end else begin : note_early
        hbf_rd_pipe #(.W(4), .N(CH_D)) u_v (.clk, .rst_n(rs_mid), .i(fn_valid), .o(dn_valid));
        hbf_rd_pipe #(.W($bits(dn_b) + 6), .N(CH_D), .R(0)) u_d (.clk, .rst_n(rs_mid),
            .i({fn_b, &fn_pair[1], &fn_pair[0], fn_bad, fn_copy}), .o({dn_b, dn_last, dn_bad, dn_copy}));
    end
    hbf_rd_pipe #(.W(3*NPL + 4), .N(CH_D)) u_ch_up_v (.clk, .rst_n(rs_mid),
        .i({b_np_idle, b_np_data, b_wr_busy, f_ue_valid, f_pe_valid}), .o({m_np_idle, m_np_data, m_wr_busy, m_ue_valid, m_pe_valid}));
    hbf_rd_pipe #(.W(2*(2*PAGE_W + 8)), .N(CH_D), .R(0)) u_ch_up (.clk, .rst_n(rs_mid),
        .i({f_ue_page, f_pe_page, f_pe_lvl, f_pe_ncorr, f_pe_uecc, f_pe_erased}),
        .o({m_ue_page, m_pe_page, m_pe_lvl, m_pe_ncorr, m_pe_uecc, m_pe_erased}));
    hbf_rd_pipe #(.W(4), .N(PR)) u_pr_ev (.clk, .rst_n(rs_top), .i({m_ue_valid, m_pe_valid}), .o({ue_valid, pe_valid}));
    hbf_rd_pipe #(.W(2*(2*PAGE_W + 8)), .N(PR), .R(0)) u_pr_ed (.clk, .rst_n(rs_top),
        .i({m_ue_page, m_pe_page, m_pe_lvl, m_pe_ncorr, m_pe_uecc, m_pe_erased}),
        .o({ue_page, pe_page, pe_lvl, pe_ncorr, pe_uecc, pe_erased}));

    assign d_idle = (&p_idle) && d_rd_pend == '0;

    // ------------------------------------------------------------ ports
    for (genvar p = 0; p < 4; p++) begin : port
        logic                       id_re, id_ar_we, id_r_we, ls_we, ls_re;
        logic [ID_W-6:0]            id_raddr, id_ar_waddr, id_r_waddr;
        logic [31:0]                id_ar_q, id_r_q, id_ar_wmask, id_ar_wdata, id_r_wmask, id_r_wdata;
        logic [LST_LG+BEAT_W-1:0]   ls_waddr, ls_raddr;
        logic [LS_W-1:0]            ls_wdata, ls_rdata;
        hbf_rd_port `RD_MACRO((.PL_LG(PL_LG), .LST_LG(LST_LG), .XD(XD))) u_port (
            .clk, .rst_n(rs_port), .cfg_max_lvl(t_max_lvl), .refuse, .idle(p_idle[p]),
            .ar_valid(ar_valid[p]), .ar_ready(ar_ready[p]), .ar_id(ar_id[p]), .ar_addr(ar_addr[p]),
            .ar_len(ar_len[p]), .ar_user(ar_user[p]),
            .r_valid(r_valid[p]), .r_ready(r_ready[p]), .r_id(r_id[p]), .r_data(r_data[p]), .r_resp(r_resp[p]),
            .r_last(r_last[p]), .r_user(r_user[p]),
            .id_re, .id_raddr, .id_ar_q, .id_r_q, .id_ar_we, .id_ar_waddr, .id_ar_wmask, .id_ar_wdata,
            .id_r_we, .id_r_waddr, .id_r_wmask, .id_r_wdata,
            .lq_valid(lq_valid[p]), .lq_ready(lq_ready[p]), .lq_page(lq_page[p]), .lq_stage(lq_stage[p]),
            .lq_batch(lq_batch[p]), .lr_valid(lr_valid[p]), .lr_ok(lr_ok[p]), .lr_e(lr_e[p]),
            .ls_we, .ls_waddr, .ls_wdata, .ls_re, .ls_raddr, .ls_rdata,
            .pgo, .bq_valid(bq_valid[p]), .bq_ready(bq_ready[p]), .bq_b(bq_b[p]), .bq_beat(bq_beat[p]), .bq_last(bq_last[p]),
            .bd_data(bd_data[p]), .bd_st(bd_st[p]), .bd_lvl(bd_info[p][6:4]), .bd_over(bd_info[p][3]),
            .bd_err(bd_info[p][2:1]), .bd_dead(bd_info[p][0]));
        hbf_ram_bw #(.AW(ID_W-5), .DW(32)) u_id_ar (
            .clk, .we(id_ar_we), .waddr(id_ar_waddr), .wmask(id_ar_wmask), .wdata(id_ar_wdata),
            .re(id_re), .raddr(id_raddr), .rdata(id_ar_q));
        hbf_ram_bw #(.AW(ID_W-5), .DW(32)) u_id_r (
            .clk, .we(id_r_we), .waddr(id_r_waddr), .wmask(id_r_wmask), .wdata(id_r_wdata),
            .re(id_re), .raddr(id_raddr), .rdata(id_r_q));
        ram_1r1w #(.AW(LST_LG+BEAT_W), .DW(LS_W)) u_list (
            .clk, .we(ls_we), .waddr(ls_waddr), .wdata(ls_wdata), .re(ls_re), .raddr(ls_raddr), .rdata(ls_rdata));
`ifndef SYNTHESIS
        /* verilator lint_off SYNCASYNCNET */
        a_ram: assert property (@(posedge clk) disable iff (!rs_top)
                                !(ls_we && ls_re && ls_waddr == ls_raddr) && !(id_ar_we && id_re && id_ar_waddr == id_raddr) &&
                                !(id_r_we && id_re && id_r_waddr == id_raddr)) else $error("a word is read while it is written");
        /* verilator lint_on SYNCASYNCNET */
`endif
    end

    hbf_rd_xbar #(.PL_LG(PL_LG), .XD(XD), .XQ_LO(XQ_LO)) u_xbar (
        .clk, .rst_n(rs_top), .lq_valid, .lq_ready, .lq_page, .lq_stage, .lq_batch,
        .inv_valid(t_inv_valid), .inv_page(t_inv_page), .inv_block(t_inv_block),
        .l1_valid, .l1_inv, .l1_blk, .lr_void, .l1_port, .l1_page, .l1_stage, .l1_batch,
        .la_valid, .la_ok, .la_e, .la_port, .lr_valid, .lr_ok, .lr_e,
        .bq_valid, .bq_ready, .bq_b, .bq_beat, .bq_last, .pb_re, .pb_raddr, .pb_rdata,
        .g1_valid, .g1_b, .g1_last, .g2_info, .bd_data, .bd_st, .bd_info);

    // ------------------------------------------------------------ groups of planes
    for (genvar g = 0; g < 4; g++) begin : grp
        localparam int C = g % 2, H = g / 2;    // core-die channel, and which of its two groups
        logic [NP-1:0] g_idle, g_data, g_wrb, g_pend, g_lat;
        logic          w_we;                    // write port of the two page buffers
        logic [PL_LG+3:0] w_addr;
        logic [1:0][513:0] w_data;
        for (genvar i = 0; i < NP; i++) begin : pl
            assign g_idle[i]          = m_np_idle[4*i+g];
            assign g_data[i]          = m_np_data[4*i+g];
            assign g_wrb[i]           = m_wr_busy[4*i+g];
            assign d_rd_pend[4*i+g]   = g_pend[i];
            assign d_rd_lat[4*i+g]    = g_lat[i];
        end
        hbf_rd_dir `RD_MACRO((.PL_LG(PL_LG), .BLK_LG(BLK_LG), .NP_Q(NP_Q), .LAT_Q(LAT_Q))) u_dir (
            .clk, .rst_n(rs_dir), .cfg_retry_host(t_retry_host), .cfg_max_lvl(t_max_lvl), .cfg_gather(gather), .go_all,
            .any_held(any_held[g]), .ev_batch(ev_batch[g]),
            .l1_valid(l1_valid[g]), .l1_inv(l1_inv[g]), .l1_blk(l1_blk[g]), .lr_void, .l1_port(l1_port[g]),
            .l1_page(l1_page[g]), .l1_stage(l1_stage[g]), .l1_batch(l1_batch[g]),
            .la_valid(la_valid[g]), .la_ok(la_ok[g]), .la_e(la_e[g]), .la_port(la_port[g]),
            .g1_valid(g1_valid[g]), .g1_b(g1_b[g]), .g1_last(g1_last[g]), .g2_info(g2_info[g]),
            .np_idle(g_idle), .np_data(g_data), .wr_busy(g_wrb), .rd_pend(g_pend), .rd_lat(g_lat),
            .ck_valid(ck_valid[g]), .ck_b(ck_b[g]), .ck_row(ck_row[g]), .ck_take(ck_take[g]),
            .kr_valid(kr_valid[g]), .kr_b, .kr_retired(lk_retired), .kr_over(lk_over),
            .kr_blank(lk_blank), .kr_pend(pw_hit), .kr_part(pw_part),
            .sn_valid(sn_valid[g]), .sn_b(sn_b[g]), .sn_row(sn_row[g]), .sn_lvl(sn_lvl[g]), .sn_take(m_sn_take[g]),
            .xf_valid(xf_valid[g]), .xf_b(xf_b[g]), .xf_row(xf_row[g]), .xf_lvl(xf_lvl[g]), .xf_take(m_xf_take[g]),
            .fe_valid(dn_valid[C][H]), .fe_b(dn_b[C]), .fe_last(dn_last[C]), .fe_bad(dn_bad[C]), .fe_copy(dn_copy[C]),
            .dd_valid(UE_RET && dd_valid[C][H]), .dd_retire(UE_RET && ue_retire[C]), .dd_b(UE_RET ? dd_b[C] : b_t'(0)),
            .pgo(pgo[g]));
        // the fills sit at the bottom: groups 0, 1 (above the middle of the field) get their writes one cycle later,
        // which is still not later than the note to the directory
        // It only takes what is meant for its group: the other half of the writes would move 1,028 wires of 0.6 mm for nothing.
        if (H == 0 && W_UP != 0) begin : w_late
            always_ff @(posedge clk or negedge rs_mid)
                if (!rs_mid) w_we <= 1'b0;
                else         w_we <= fe_valid[C][H];
            always_ff @(posedge clk) if (fe_valid[C][H]) {w_addr, w_data} <= {fe_b[C], fe_pair[C], fe_data[C]};
        end else begin : w_now
            assign {w_we, w_addr, w_data} = {fe_valid[C][H], fe_b[C], fe_pair[C], fe_data[C]};
        end
        for (genvar h = 0; h < 2; h++) begin : half
            ram_1r1w #(.AW(PL_LG+4), .DW(514)) u_buf (
                .clk, .we(w_we), .waddr(w_addr), .wdata(w_data[h]),
                .re(pb_re[g][h]), .raddr(pb_raddr[g]), .rdata(pb_rdata[g][h]));
        end
`ifndef SYNTHESIS
        /* verilator lint_off SYNCASYNCNET */
        a_ram: assert property (@(posedge clk) disable iff (!rs_top)
                                !(w_we && |pb_re[g] && w_addr == pb_raddr[g]))
            else $error("a word is read while it is written");
        /* verilator lint_on SYNCASYNCNET */
`endif
    end

    hbf_rd_sense #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .SN_D(CH_D), .KR_D(LK_LAT)) u_sense (
        .clk, .rst_n(rs_top), .rst_sn_n(rs_bot), .cfg_batch_wait(t_batch_wait), .cfg_thr_gap(m_thr_gap), .thr_severe(t_severe),
        .refuse, .any_held, .ev_batch, .cfg_gather(gather), .go_all,
        .ck_valid, .ck_b, .ck_row, .ck_take, .lk_valid, .lk_block, .lk_page(pw_page), .lk_tag(pw_tag),
        .kr_valid, .kr_b,
        .sn_valid(m_sn_valid), .sn_b(m_sn_b), .sn_row(m_sn_row), .sn_lvl(m_sn_lvl), .sn_take,
        .nc_valid, .nc_ready, .nc_plane, .nc_row, .nc_lvl, .ev_sense(), .ev_block());   // hbf_cmd reports the senses

    // ------------------------------------------------------------ core-die channels
    logic [1:0][2*CW_W-1:0] nq_reg;             // the last beat of each channel, for bq_data as well
    for (genvar c = 0; c < 2; c++) begin : cd
        logic                   dc_v, dq_v;
        logic [TAG_W-1:0]       dc_tag, dq_tag;
        logic [1:0]             dq_vi, dq_uecc, dq_erased;
        logic [1:0][TAG_W-1:0]  dq_tagi;
        logic [1:0][CW_W-1:0]   dc_code;
        logic [1:0][511:0]      dq_data;
        logic [1:0][2:0]        dq_ncorr;
        assign dq_v      = dq_vi[0];            // both decoders walk in step
        assign dq_tag    = dq_tagi[0];
        assign nq_reg[c] = dc_code;
        hbf_rd_fill #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .SL_LG(TAG_W-5), .SCR(SCR), .XF_D(CH_D)) u_fill (
            .clk, .rst_n(rs_bot), .ch(1'(c)), .cfg_max_lvl(m_max_lvl), .cfg_cecc_thr(m_cecc_thr),
            .xf_valid({m_xf_valid[c+2], m_xf_valid[c]}), .xf_b({m_xf_b[c+2], m_xf_b[c]}), .xf_row({m_xf_row[c+2], m_xf_row[c]}),
            .xf_lvl({m_xf_lvl[c+2], m_xf_lvl[c]}), .xf_take({xf_take[c+2], xf_take[c]}),
            .nd_valid(nd_valid[c]), .nd_plane(nd_plane[c]), .nd_beat(nd_beat[c]), .nd_free(nd_free[c]),
            .nq_valid(nq_valid[c]), .nq_own(b_own), .nq_data(nq_data[c]),
            .dc_v, .dc_tag, .dc_code, .dq_v, .dq_tag, .dq_data, .dq_ncorr, .dq_uecc, .dq_erased,
            .cp_valid(fw_valid && fw_tag[0] == 1'(c)), .cp_h(fw_tag[1]), .cp_b(fw_tag[PL_LG:2]), .cp_pair(fw_pair),
            .cp_there(fw_there), .cp_data(fw_data), .cp_take(cp_take[c]),
            .fe_valid(fe_valid[c]), .fe_b(fe_b[c]), .fe_pair(fe_pair[c]), .fe_bad(fe_bad[c]), .fe_copy(fe_copy[c]), .fe_data(fe_data[c]),
            .fn_valid(fn_valid[c]), .fn_b(fn_b[c]), .fn_pair(fn_pair[c]), .fn_bad(fn_bad[c]), .fn_copy(fn_copy[c]),
            .ue_valid(f_ue_valid[c]), .ue_page(f_ue_page[c]), .dd_valid(dd_valid[c]), .dd_b(dd_b[c]),
            .pe_valid(f_pe_valid[c]), .pe_page(f_pe_page[c]), .pe_lvl(f_pe_lvl[c]), .pe_ncorr(f_pe_ncorr[c]),
            .pe_uecc(f_pe_uecc[c]), .pe_erased(f_pe_erased[c]));
        for (genvar w = 0; w < 2; w++) begin : dec
            hbf_ecc_dec `RD_MACRO((.TAG_W(TAG_W))) u_dec (
                .clk, .rst_n(rs_dec), .v(dc_v), .tag(dc_tag), .code(dc_code[w]),
                .o_v(dq_vi[w]), .o_tag(dq_tagi[w]), .o_data(dq_data[w]), .o_ncorr(dq_ncorr[w]),
                .o_uecc(dq_uecc[w]), .o_erased(dq_erased[w]));
        end
    end
    // hbf_boot reads the last beat in pieces of 72 bits: bq_sel registered at the pin, bq_data out of a register
    always_ff @(posedge clk) bq_data <= nq_reg[b_sel[4]][72 * b_sel[3:0] +: 72];
endmodule
`undef RD_MACRO

// N registers in a row that synthesis keeps apart from others with the same contents: copies for several places of the core.
(* keep_hierarchy *)
module hbf_rd_own #(
    parameter int W = 1,
    parameter int N = 1
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [W-1:0]    d,
    output logic [W-1:0]    q
);
    /* verilator lint_off SYNCASYNCNET */       // for a reset the released level is data in here and the reset of what is behind it
    logic [N-1:0][W-1:0] r;
    /* verilator lint_on SYNCASYNCNET */
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) r <= '0;
        else begin
            r[0] <= d;
            for (int k = 1; k < N; k++) r[k] <= r[k-1];
        end
    assign q = r[N-1];
endmodule

// N registers in a row, for pins and long ways of the layout; levels and pulses alike, with reset only if R.
module hbf_rd_pipe #(
    parameter int W = 1,
    parameter int N = 1,
    parameter bit R = 1
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [W-1:0]    i,
    output logic [W-1:0]    o
);
    if (N == 0) begin : none
        assign o = i;
    end else begin : regs
        logic [N-1:0][W-1:0] q;
        if (R) begin : r
            always_ff @(posedge clk or negedge rst_n)
                if (!rst_n) q <= '0;
                else begin
                    q[0] <= i;
                    for (int k = 1; k < N; k++) q[k] <= q[k-1];
                end
        end else begin : nr
            always_ff @(posedge clk) begin
                q[0] <= i;
                for (int k = 1; k < N; k++) q[k] <= q[k-1];
            end
        end
        assign o = q[N-1];
    end
endmodule
`default_nettype wire
