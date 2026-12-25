// hbf_wr_core: write path of one HBF channel (5.4, 5.6, 5.7, 11.5.2 of the specification).
// This is the wrapper with the memories; the logic is in
//
//   4 x AW, W -> hbf_wr_in    one command and one beat per cycle; pages leave the read buffers; data memory
//             -> hbf_wr_dir   which page does a command belong to, 2**UN_LG pages at a time; hbf_blk: is it its turn,
//                             and where to?
//             -> hbf_wr_pln   takes the plane from the read path; erase (page 0), program; reports the end
//             -> hbf_wr_ld    data memory -> scrambler -> encoders -> I/O latch, commands to hbf_cmd
//             -> hbf_wr_ans   4 x B, one answer per command, equal IDs in order
//      reads  -> hbf_wr_fw    what is there of a page that waits
//
// Answers: BUSER = {info[2:0], status[3:0], AWUSER[1:0]}, BRESP = SLVERR for every status but 0.
//   0x0        the page is in the NAND
//   0x1        outside the capacity, or the block is retired
//   0x2        this piece of 64 bytes, or this page, has been written already
//   0x3        AWUSER[8:3] is not 0, AWUSER[1:0] is not 00, AWADDR[5:0] is not 0, or the burst goes over the end of a page
//   0x4        cfg_max_units pages, or 2**CM_LG - 32 commands are waiting; for a page 0 also: hbf_blk has no block for
//              it at the moment
//   0x5        the page was not complete within cfg_t_collect
//   0x6 info 1 a page before this one is missing, or the block was erased or exchanged by an ADMIN command
//   0x6 info 2 a page before this one could not be programmed; start again with page 0
//   0x7        this page could not be programmed; start again with page 0
//   0x8 info 1 no block is left for it, it is retired now
//   0x9 info 1 severe throttling
//   0xD info 3 the channel is being stopped
// An answer leaves after the last beat of its burst and after the answers of all older commands of its port with
// the same ID (of its lower OID_W bits, to be exact: IDs that differ only above them wait for each other, too).
//
// For the read path (order of 5.4.3; see also the header of hbf_rd_core.sv)
// - pw_*: from the cycle after AWREADY on, until hbf_blk has the page in its table, a look-up of the page gets pw_hit = 1:
//   it must not be sensed. pw_part = 0: nothing of it can be read yet, all beats get 0xA. pw_part = 1: 32 pairs of
//   beats follow on fw_* for the page buffer pw_tag, in order; a beat with fw_there = 0 has not arrived and gets 0xA. The
//   data are as the host wrote them, not scrambled. The next read has to ask again, so nothing of it may be kept.
// - inv_*: one page (2 cycles after AWREADY), or all pages of a block (written anew from page 0, taken away or retired),
//   may not be used for new reads any more, also if they are on their way from the array into a buffer.
// - wr_busy: raised, then the write path waits 4 cycles, then for rd_lat = 0 and np_idle = 1. If a plane does not come
//   free, others go first. rd_pend: a plane that was given back is not taken again before a read that waits for it has
//   had its turn, see hbf_wr_pln.
// For hbf_blk: questions in the order in which the pages arrived. The plane is given back when the program has ended,
//   for a page 0 when DONE has been answered and the block has been taken out of the read buffers. er_* is always taken.
// After a reset AWREADY comes when the tables have been cleared, 2**(OID_W+2) cycles later.
`default_nettype none
module hbf_wr_core
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_wr_pkg::*;
#(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes, 4..8
    parameter int BLK_LG = 10,                  // pages of a block, 3..10
    parameter int LB_W   = 6,                   // 2**LB_W blocks of a plane that the host sees
    parameter int UN_LG  = 6,                   // 2**UN_LG pages may wait
    parameter int CM_LG  = 10,                  // 2**CM_LG commands, 32 of them for refused ones; at most UN_LG + 6
    parameter int OID_W  = 12                   // so many bits of an ID are looked at for the order of the answers
) (
    input  wire                             clk,
    input  wire                             rst_n,
    output logic                            wr_idle,        // no page, no answer and no erase is under way (for `quiet`)

    // settings, may change at any time
    input  wire  [7:0]                      cfg_max_units,  // so many pages may wait, at most 2**UN_LG; one more: 0x4
    input  wire  [31:0]                     cfg_t_collect,  // time from the first command of a page to its last beat, in
                                                            // steps of 1,024 cycles; 0: no limit
    input  wire  [7:0]                      cfg_max_prog,   // planes that may program at a time (thr_max_prog of hbf_therm)
    input  wire  [7:0]                      cfg_max_erase,  // planes that may erase at a time
    input  wire                             cfg_severe,     // severe throttling: nothing new is started, 0x9 for all that
                                                            // waits. AWREADY stays high, hbf_route closes the door
    input  wire                             stop,           // EN = 0 or stop_req: pages that are not complete get 0xD, the
                                                            // others are programmed
    input  wire                             flush,          // `flushing` of hbf_route: beats that come now may be made up and
                                                            // do not count, pages that are not complete are given up

    // host, by way of hbf_route
    input  wire  [3:0]                      aw_valid,
    output logic [3:0]                      aw_ready,
    input  wire  [3:0][ID_W-1:0]            aw_id,
    input  wire  [3:0][ADDR_W-1:0]          aw_addr,
    input  wire  [3:0][7:0]                 aw_len,
    input  wire  [3:0][USER_W-1:0]          aw_user,
    input  wire  [3:0]                      w_valid,
    output logic [3:0]                      w_ready,
    input  wire  [3:0][511:0]               w_data,
    input  wire  [3:0]                      w_last,         // not used: a burst ends after AWLEN + 1 beats
    output logic [3:0]                      b_valid,
    input  wire  [3:0]                      b_ready,
    output logic [3:0][ID_W-1:0]            b_id,
    output logic [3:0][2:0]                 b_resp,
    output logic [3:0][USER_W-1:0]          b_user,

    // read path: see above. pw_tag is the page buffer that waits, {kr_b, group}
    input  wire                             pw_valid,
    input  wire  [PAGE_W-1:0]               pw_page,
    input  wire  [PL_LG:0]                  pw_tag,
    output logic                            pw_hit,         // both one cycle later
    output logic                            pw_part,
    output logic                            fw_valid,
    input  wire                             fw_ready,
    output logic [PL_LG:0]                  fw_tag,
    output logic [4:0]                      fw_pair,        // 0 .. 31
    output logic [1:0]                      fw_there,       // even beat, odd beat
    output logic [1:0][511:0]               fw_data,
    output logic                            inv_valid,
    output logic [PAGE_W-1:0]               inv_page,
    output logic                            inv_block,      // every page of the block of inv_page
    output logic [(1<<PL_LG)-1:0]           wr_busy,
    input  wire  [(1<<PL_LG)-1:0]           rd_lat,
    input  wire  [(1<<PL_LG)-1:0]           rd_pend = '0,   // may stay open: then a read that waits has 64 cycles for its turn

    // hbf_blk: questions and reports, erases of its jobs, blocks whose contents are gone
    output logic                            wb_valid,
    input  wire                             wb_ready,
    output logic [2:0]                      wb_op,          // WB_*
    output logic [LB_W+PL_LG-1:0]           wb_block,       // {block of the plane, plane}
    output logic [BLK_LG-1:0]               wb_page,
    input  wire                             wa_valid,
    input  wire  [3:0]                      wa_status,
    input  wire  [2:0]                      wa_info,
    input  wire  [PB_W-1:0]                 wa_phys,
    input  wire                             wa_erase,
    input  wire  [NEXT_W-1:0]               wa_next,
    input  wire                             er_valid,
    output logic                            er_ready,
    input  wire  [PL_LG-1:0]                er_plane,
    input  wire  [PB_W-1:0]                 er_phys,
    output logic                            ed_valid,       // one cycle
    output logic [PL_LG-1:0]                ed_plane,
    output logic                            ed_fail,
    input  wire                             ib_valid,
    output logic                            ib_ready,
    input  wire  [LB_W+PL_LG-1:0]           ib_block,

    // hbf_boot borrows a plane for a page of its tables while the channel runs: raised like wr_busy above, then nothing
    // of the write path runs there until lp_req falls. Boot may let lp_req fall before the grant. 2 cycles or more between
    // two requests: then lp_gnt always belongs to the plane that is on lp_plane
    input  wire                             lp_req,
    input  wire  [PL_LG-1:0]                lp_plane,       // steady while lp_req = 1
    output logic                            lp_gnt,

    // core dies, by way of hbf_cmd
    output logic [1:0]                      wc_valid,
    input  wire  [1:0]                      wc_ready,
    output logic [1:0][2:0]                 wc_op,
    output logic [1:0][PL_LG-1:0]           wc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     wc_row,         // {physical block, page of the block}
    output logic [1:0]                      wi_valid,
    output logic [1:0][PL_LG-1:0]           wi_plane,
    output logic [1:0][4:0]                 wi_beat,
    output logic [1:0][2*CW_W-1:0]          wi_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,        // np_idle_o of hbf_cmd
    input  wire  [(1<<PL_LG)-1:0]           np_fail,        // from the pins: of the last program or erase, with np_idle

    // events for hbf_log: EV_PROG (code 7), EV_ERASE (code 7); numbers since the reset
    output logic                            we_valid,
    input  wire                             we_ready,
    output event_t                          we_event,
    output logic [31:0]                     st_units,       // pages of which a first piece was accepted
    output logic [31:0]                     st_pages,       // pages programmed
    output logic [31:0]                     st_erases       // blocks erased
);
    localparam int X_W  = UN_LG + BEAT_W;       // {page, beat}
    localparam int IF_W = UN_LG + PB_W + LB_W + BLK_LG;

    // ------------------------------------------------------------ host's side
    logic                       up, cm_valid, cm_take, vd_valid, vd_ref, ivo_valid, ivo_done, bt_valid, bt_junk, pw_in;
    logic [1:0]                 cm_port, vd_port, dm_we;
    cmd_t                       cm;
    logic [X_W-1:0]             vd_x, bt_x;
    logic [7:0]                 vd_len;
    logic [PAGE_W-1:0]          ivo_page;
    logic [X_W-2:0]             dm_waddr;
    logic [511:0]               dm_wdata;
    logic [3:0]                 rf_valid, rf_ready;
    logic [3:0][X_W-1:0]        rf_x;
    logic [3:0][CM_LG-1:0]      rf_slot;
    logic                       in_idle, ans_idle, dir_idle, pln_idle, ld_idle, fw_idle;
    hbf_wr_in #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .X_W(X_W)) u_in (
        .clk, .rst_n, .up, .flush, .idle(in_idle),
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid, .w_ready, .w_data,
        .inv_valid, .inv_page, .inv_block, .pw_page, .pw_in,
        .cm_valid, .cm_port, .cm, .cm_take, .vd_valid, .vd_port, .vd_ref, .vd_x, .vd_len,
        .ivo_valid, .ivo_page, .ivo_done, .bt_valid, .bt_x, .bt_junk,
        .dm_we, .dm_waddr, .dm_wdata, .rf_valid, .rf_slot(rf_x), .rf_ready);
    always_comb for (int p = 0; p < 4; p++) rf_slot[p] = rf_x[p][CM_LG-1:0];

    // ------------------------------------------------------------ pages that wait
    logic                       fq_valid, fd_valid, fs_valid, low, al_valid, al_ready, al_ref, al_first, un_done;
    logic                       pl_room, go_valid, go_erase, rel_valid, rp_valid, cl_we, cl_re, tm_we, tm_re, ar_we;
    logic [UN_LG-1:0]           fq_unit, fd_unit, al_unit, un_unit, un_dunit, go_unit, rp_unit;
    logic [UN_LG-1:0]           cl_waddr, cl_raddr, tm_waddr, tm_raddr, ar_waddr;
    logic [PL_LG:0]             fq_tag;
    logic [CM_LG-1:0]           fs_slot, al_prev;
    logic [1:0]                 al_port, rp_kind;
    logic [ID_W-1:0]            al_id;
    code_t                      al_code, un_code;
    logic [(1<<UN_LG)-1:0]      rq;
    logic [LB_W+BLK_LG+PL_LG-1:0] go_page;
    logic [PB_W-1:0]            go_phys;
    logic [PL_LG-1:0]           rel_plane;
    logic [CM_LG+63:0]          cl_wdata, cl_rdata;
    logic [31:0]                tm_wdata, tm_rdata;
    logic [63:0]                ar_wmask, ar_wdata, ar_rdata;
    hbf_wr_dir #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG), .CM_LG(CM_LG)) u_dir (
        .clk, .rst_n, .idle(dir_idle), .cfg_max_units, .cfg_t_collect, .cfg_severe, .stop, .flush,
        .cm_valid, .cm_port, .cm, .cm_take, .vd_valid, .vd_port, .vd_ref, .vd_x, .vd_len, .ivo_valid, .ivo_page, .ivo_done,
        .bt_valid, .bt_x, .bt_junk,
        .pw_valid, .pw_page, .pw_tag, .pw_in, .pw_hit, .pw_part, .fq_valid, .fq_unit, .fq_tag, .fd_valid, .fd_unit,
        .fs_valid, .fs_slot, .low, .al_valid, .al_ready, .al_port, .al_id, .al_ref, .al_code, .al_unit, .al_first, .al_prev,
        .rq, .un_unit, .un_code, .un_done, .un_dunit,
        .wb_valid, .wb_ready, .wb_op, .wb_block, .wb_page, .wa_valid, .wa_status, .wa_info, .wa_phys, .wa_erase, .wa_next,
        .ib_valid, .ib_ready, .ib_block,
        .pl_room, .go_valid, .go_unit, .go_page, .go_phys, .go_erase, .rel_valid, .rel_plane, .rp_valid, .rp_unit, .rp_kind,
        .cl_we, .cl_waddr, .cl_wdata, .cl_re, .cl_raddr, .cl_rdata, .tm_we, .tm_waddr, .tm_wdata, .tm_re, .tm_raddr, .tm_rdata,
        .ar_we, .ar_waddr, .ar_wmask, .ar_wdata, .st_units);
    ram_1r1w #(.AW(UN_LG), .DW(CM_LG+64)) u_claim (.clk, .we(cl_we), .waddr(cl_waddr), .wdata(cl_wdata),
                                                   .re(cl_re), .raddr(cl_raddr), .rdata(cl_rdata));
    ram_1r1w #(.AW(UN_LG), .DW(32)) u_time (.clk, .we(tm_we), .waddr(tm_waddr), .wdata(tm_wdata),
                                            .re(tm_re), .raddr(tm_raddr), .rdata(tm_rdata));

    // ------------------------------------------------------------ answers
    logic                       who_we, who_re, st_we, st_re, un_we, un_re, idn_we, idn_re, la_we, la_re, uf_we, uf_re, fr_we, fr_re;
    logic [CM_LG-1:0]           who_waddr, who_raddr, st_waddr, st_raddr, un_waddr, un_raddr, un_wdata, un_rdata;
    logic [CM_LG-1:0]           idn_waddr, idn_raddr, idn_wdata, idn_rdata, uf_wdata, uf_rdata, fr_waddr, fr_raddr, fr_wdata, fr_rdata;
    logic [ID_W+1:0]            who_wdata, who_rdata;
    logic [8:0]                 st_wdata, st_rdata;
    logic [OID_W+1:0]           la_waddr, la_raddr;
    logic [CM_LG:0]             la_wdata, la_rdata;
    logic [UN_LG-1:0]           uf_waddr, uf_raddr;
    hbf_wr_ans #(.CM_LG(CM_LG), .UN_LG(UN_LG), .OID_W(OID_W), .KEEP(CM_LG > 6 ? 32 : 8)) u_ans (
        .clk, .rst_n, .up, .idle(ans_idle),
        .fs_valid, .fs_slot, .low, .al_valid, .al_ready, .al_port, .al_id, .al_ref, .al_code, .al_unit, .al_first, .al_prev,
        .rf_valid, .rf_slot, .rf_ready, .rq, .un_unit, .un_code, .un_done, .un_dunit,
        .b_valid, .b_ready, .b_id, .b_resp, .b_user,
        .who_we, .who_waddr, .who_wdata, .who_re, .who_raddr, .who_rdata, .st_we, .st_waddr, .st_wdata, .st_re, .st_raddr, .st_rdata,
        .un_we, .un_waddr, .un_wdata, .un_re, .un_raddr, .un_rdata, .idn_we, .idn_waddr, .idn_wdata, .idn_re, .idn_raddr, .idn_rdata,
        .la_we, .la_waddr, .la_wdata, .la_re, .la_raddr, .la_rdata, .uf_we, .uf_waddr, .uf_wdata, .uf_re, .uf_raddr, .uf_rdata,
        .fr_we, .fr_waddr, .fr_wdata, .fr_re, .fr_raddr, .fr_rdata);
    ram_1r1w #(.AW(CM_LG), .DW(ID_W+2)) u_who (.clk, .we(who_we), .waddr(who_waddr), .wdata(who_wdata),
                                               .re(who_re), .raddr(who_raddr), .rdata(who_rdata));
    ram_1r1w #(.AW(CM_LG), .DW(9)) u_st (.clk, .we(st_we), .waddr(st_waddr), .wdata(st_wdata), .re(st_re), .raddr(st_raddr), .rdata(st_rdata));
    ram_1r1w #(.AW(CM_LG), .DW(CM_LG)) u_un (.clk, .we(un_we), .waddr(un_waddr), .wdata(un_wdata),
                                             .re(un_re), .raddr(un_raddr), .rdata(un_rdata));
    ram_1r1w #(.AW(CM_LG), .DW(CM_LG)) u_idn (.clk, .we(idn_we), .waddr(idn_waddr), .wdata(idn_wdata),
                                              .re(idn_re), .raddr(idn_raddr), .rdata(idn_rdata));
    ram_1r1w #(.AW(CM_LG), .DW(CM_LG)) u_free (.clk, .we(fr_we), .waddr(fr_waddr), .wdata(fr_wdata),
                                               .re(fr_re), .raddr(fr_raddr), .rdata(fr_rdata));
    ram_1r1w #(.AW(UN_LG), .DW(CM_LG)) u_first (.clk, .we(uf_we), .waddr(uf_waddr), .wdata(uf_wdata),
                                                .re(uf_re), .raddr(uf_raddr), .rdata(uf_rdata));
    // last command of every class of IDs, one bank per port
    logic [3:0][CM_LG:0]        la_q;
    logic [1:0]                 la_b;
    for (genvar p = 0; p < 4; p++) begin : last
        ram_1r1w #(.AW(OID_W), .DW(CM_LG+1)) u_la (
            .clk, .we(la_we && la_waddr[OID_W+1:OID_W] == 2'(p)), .waddr(la_waddr[OID_W-1:0]), .wdata(la_wdata),
            .re(la_re && la_raddr[OID_W+1:OID_W] == 2'(p)), .raddr(la_raddr[OID_W-1:0]), .rdata(la_q[p]));
    end
    always_ff @(posedge clk) if (la_re) la_b <= la_raddr[OID_W+1:OID_W];
    assign la_rdata = la_q[la_b];

    // ------------------------------------------------------------ planes
    logic                       ld_valid, ld_ready, ec_valid, ec_ready, if_we, if_re;
    logic [1:0]                 ld_room, ec_room;
    logic [UN_LG-1:0]           ld_unit;
    logic [PL_LG-1:0]           ld_plane, ec_plane;
    logic [BLK_LG-1:0]          ld_pg;
    logic [PB_W-1:0]            ld_phys, ec_phys;
    logic [PL_LG:0]             if_waddr, if_raddr;
    logic [IF_W-1:0]            if_wdata, if_rdata;
    hbf_wr_pln #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG)) u_pln (
        .clk, .rst_n, .idle(pln_idle), .cfg_max_prog, .cfg_max_erase,
        .pl_room, .go_valid, .go_unit, .go_page, .go_phys, .go_erase, .rel_valid, .rel_plane, .rp_valid, .rp_unit, .rp_kind,
        .er_valid, .er_ready, .er_plane, .er_phys, .ed_valid, .ed_plane, .ed_fail, .lp_req, .lp_plane, .lp_gnt,
        .wr_busy, .rd_lat, .rd_pend, .np_idle, .np_fail,
        .ld_room, .ec_room, .ld_valid, .ld_ready, .ld_unit, .ld_plane, .ld_pg, .ld_phys, .ec_valid, .ec_ready, .ec_plane, .ec_phys,
        .wc_taken(wc_valid & wc_ready), .wc_plane,
        .in_we(if_we), .in_waddr(if_waddr), .in_wdata(if_wdata), .in_re(if_re), .in_raddr(if_raddr), .in_rdata(if_rdata),
        .we_valid, .we_ready, .we_event, .st_pages, .st_erases);
    ram_1r1w #(.AW(PL_LG+1), .DW(IF_W)) u_info (.clk, .we(if_we), .waddr(if_waddr), .wdata(if_wdata),
                                                .re(if_re), .raddr(if_raddr), .rdata(if_rdata));

    // ------------------------------------------------------------ data memory: written by the host, read page by page
    logic                       lm_re, fm_re;
    logic [X_W-2:0]             lm_raddr, fm_raddr;
    logic [1:0][511:0]          dm_rdata;
    for (genvar b = 0; b < 2; b++) begin : bank
        ram_1r1w #(.AW(X_W-1), .DW(512)) u_data (.clk, .we(dm_we[b]), .waddr(dm_waddr), .wdata(dm_wdata),
                                                 .re(lm_re || fm_re), .raddr(lm_re ? lm_raddr : fm_raddr), .rdata(dm_rdata[b]));
    end
    hbf_wr_ld #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .UN_LG(UN_LG)) u_ld (
        .clk, .rst_n, .idle(ld_idle), .ld_valid, .ld_ready, .ld_unit, .ld_plane, .ld_pg, .ld_phys, .ld_room,
        .ec_valid, .ec_ready, .ec_plane, .ec_phys, .ec_room, .dm_re(lm_re), .dm_raddr(lm_raddr), .dm_rdata,
        .wc_valid, .wc_ready, .wc_op, .wc_plane, .wc_row, .wi_valid, .wi_plane, .wi_beat, .wi_data);

    // ------------------------------------------------------------ reads of pages that wait
    logic                       fl_we, fl_re, ar_re;
    logic [PL_LG:0]             fl_waddr, fl_raddr;
    logic [UN_LG+PL_LG:0]       fl_wdata, fl_rdata;
    logic [UN_LG-1:0]           ar_raddr;
    hbf_wr_fw #(.PL_LG(PL_LG), .UN_LG(UN_LG)) u_fw (
        .clk, .rst_n, .idle(fw_idle), .fq_valid, .fq_unit, .fq_tag, .fd_valid, .fd_unit,
        .fr_we(fl_we), .fr_waddr(fl_waddr), .fr_wdata(fl_wdata), .fr_re(fl_re), .fr_raddr(fl_raddr), .fr_rdata(fl_rdata),
        .ar_re, .ar_raddr, .ar_rdata, .ar_wr(ar_we), .ar_wunit(ar_waddr), .dm_busy(lm_re), .dm_re(fm_re), .dm_raddr(fm_raddr), .dm_rdata,
        .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data);
    ram_1r1w #(.AW(PL_LG+1), .DW(UN_LG+PL_LG+1)) u_flist (.clk, .we(fl_we), .waddr(fl_waddr), .wdata(fl_wdata),
                                                          .re(fl_re), .raddr(fl_raddr), .rdata(fl_rdata));
    hbf_ram_bw #(.AW(UN_LG), .DW(64)) u_there (.clk, .we(ar_we), .waddr(ar_waddr), .wmask(ar_wmask), .wdata(ar_wdata),
                                               .re(ar_re), .raddr(ar_raddr), .rdata(ar_rdata));

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) wr_idle <= 1'b0;
        else        wr_idle <= in_idle && ans_idle && dir_idle && pln_idle && ld_idle && fw_idle && aw_valid == '0;
endmodule
`default_nettype wire
