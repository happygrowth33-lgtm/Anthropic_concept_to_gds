// hbf_wr_core: write path of one HBF channel (5.4, 5.6, 5.7, 11.5.2 of the specification).
// This is only a wrapper: the write path stands in two places of a channel, 1,000 um away from each other.
//
//   hbf_wr_ctl    beside hbf_route:  hbf_wr_in, hbf_wr_dir, hbf_wr_ans and their tables
//   hbf_wr_way    WAY times:         registers on the way, both directions
//   hbf_wr_dat    beside hbf_cmd:    data memory, hbf_wr_pln, hbf_wr_ld, hbf_wr_fw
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
    parameter int OID_W  = 12,                  // so many bits of an ID are looked at for the order of the answers
    parameter int WAY    = 1                    // register stages between the two halves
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
    output logic                            pw_hit,         // both 4 cycles later: a register behind the pins, two on the way back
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
    // [0] at hbf_wr_ctl, [WAY] at hbf_wr_dat
    logic [WAY:0][3:0]              cd_v, dc_v;
    logic [WAY:0][511:0]            cd_data;
    logic [WAY:0][UN_LG+7:0]        cd_bt;
    logic [WAY:0][UN_LG+PL_LG:0]    cd_fq;
    logic [WAY:0][PB_W+UN_LG+LB_W+BLK_LG+PL_LG:0] cd_go;
    logic [WAY:0][PL_LG-1:0]        cd_rel;
    logic [WAY:0][UN_LG-1:0]        dc_fd;
    logic [WAY:0][UN_LG+1:0]        dc_rp;
    hbf_wr_ctl #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG), .CM_LG(CM_LG), .OID_W(OID_W)) u_ctl (
        .clk, .rst_n, .wr_idle, .cfg_max_units, .cfg_t_collect, .cfg_severe, .stop, .flush,
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid, .w_ready, .w_data, .b_valid, .b_ready, .b_id, .b_resp, .b_user,
        .pw_valid, .pw_page, .pw_tag, .pw_hit, .pw_part, .inv_valid, .inv_page, .inv_block,
        .wb_valid, .wb_ready, .wb_op, .wb_block, .wb_page, .wa_valid, .wa_status, .wa_info, .wa_phys, .wa_erase, .wa_next,
        .ib_valid, .ib_ready, .ib_block, .st_units,
        .cd_v(cd_v[0]), .cd_data(cd_data[0]), .cd_bt(cd_bt[0]), .cd_fq(cd_fq[0]), .cd_go(cd_go[0]), .cd_rel(cd_rel[0]),
        .dc_v(dc_v[0]), .dc_fd(dc_fd[0]), .dc_rp(dc_rp[0]));
    for (genvar i = 0; i < WAY; i++) begin : way
        hbf_wr_way #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG)) u_way (.clk, .rst_n,
            .cd_v_i(cd_v[i]), .cd_data_i(cd_data[i]), .cd_bt_i(cd_bt[i]), .cd_fq_i(cd_fq[i]), .cd_go_i(cd_go[i]), .cd_rel_i(cd_rel[i]),
            .dc_v_o(dc_v[i]), .dc_fd_o(dc_fd[i]), .dc_rp_o(dc_rp[i]),
            .cd_v_o(cd_v[i+1]), .cd_data_o(cd_data[i+1]), .cd_bt_o(cd_bt[i+1]), .cd_fq_o(cd_fq[i+1]), .cd_go_o(cd_go[i+1]), .cd_rel_o(cd_rel[i+1]),
            .dc_v_i(dc_v[i+1]), .dc_fd_i(dc_fd[i+1]), .dc_rp_i(dc_rp[i+1]));
    end
    logic [2*CW_W-1:0]              wi_code;
    assign wi_data = {2{wi_code}};              // a pair of beats belongs to one of the two channels
    hbf_wr_dat #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG)) u_dat (
        .clk, .rst_n, .cfg_max_prog, .cfg_max_erase,
        .cd_v(cd_v[WAY]), .cd_data(cd_data[WAY]), .cd_bt(cd_bt[WAY]), .cd_fq(cd_fq[WAY]), .cd_go(cd_go[WAY]), .cd_rel(cd_rel[WAY]),
        .dc_v(dc_v[WAY]), .dc_fd(dc_fd[WAY]), .dc_rp(dc_rp[WAY]),
        .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data, .wr_busy, .rd_lat, .rd_pend,
        .er_valid, .er_ready, .er_plane, .er_phys, .ed_valid, .ed_plane, .ed_fail, .lp_req, .lp_plane, .lp_gnt,
        .wc_valid, .wc_ready, .wc_op, .wc_plane, .wc_row, .wi_valid, .wi_plane, .wi_beat, .wi_data(wi_code), .np_idle, .np_fail,
        .we_valid, .we_ready, .we_event, .st_pages, .st_erases);
endmodule
`default_nettype wire
