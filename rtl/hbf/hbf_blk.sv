// hbf_blk: block management of one HBF channel: which physical block holds a block of the host,
// spare blocks, wear levelling, read and erase counters, jobs of the ADMIN commands.
// This is the wrapper with the memories; hbf_blk_core has the logic.
//
// States of a block of the host (map_t in hbf_mgt_pkg). `phys` always names the block it will be written to or was
// written to last; a read of page p goes to
//   blank      holds nothing: answered with "erased" without a sense
//   filled     phys; from page `next` on nothing has been written
//   rewrite    keep = 1: phys below `next`, else `old`, which holds the contents from before the rewrite
//   failed     as before the failure. Only page 0 may follow
//   retired    nowhere, status 0x1: no physical block is left for it
// busy = 1: a page is under way (OPEN .. DONE or FAIL). For page 0 that goes to another block the entry stays as it
// was until DONE; the new number waits in a list with one place per plane. For page 0 into the same block the entry is
// blank from OPEN on. A reset in between leaves the block failed, with the contents it showed before.
//
// KEEP is meant for writing the same contents again (refresh). A rewrite that starts again at page 0 shows the contents
// from before the rewrite in all pages behind it, also in those that had been answered as written.
//
// A lost page counts for the physical block it was read from; the page that was the last one counted in its plane does not
// count again. With cfg_lost_limit of them a block is weak: it is read as before, but the next page 0 goes to another
// block, and only if none is left then, the block of the host is retired. A read never takes a block away.
//
// A block number is {block of the plane, plane}, a page number {block of the plane, page, plane}. Tables are right only
// after a `walk`; until then and while own = 1 no wb_*, ad_*, bm_*, bq_* is taken. lk_*, mp_*, ue_*, ev_* are always served.
//
// wb_* / wa_*  one question or report at a time, every one is answered with wa_valid (one cycle):
//   ASK        0; 0x1 retired; 0x6/2 a program failed and page is not 0. wa_next = page the table waits for; while
//              page 0 of a rewrite is under way (OPEN .. DONE) it is 0. Judged by the table alone: pages that wait
//              in the write path, also a page 0 in front of this one, are for the write path to know.
//   OPEN       0 with wa_phys and wa_erase (1 for page 0); 0x1; 0x6/1 page is not `next` (a job came in between);
//              0x6/2; 0x8/1 the block is retired by this command; 0x4 later again: the block of the host is bad and
//              other rewrites with KEEP hold the spare blocks of the plane, or another page 0 of the plane is
//              between OPEN and DONE/FAIL. The block is `failed` until its page 0 comes again, otherwise the next
//              page of the refused contents could go behind the old ones
//   DONE       0
//   FAIL       0x7: hand it to the host. The physical block is out of use from now on
//   ERFAIL     page 0 only; like OPEN, with another block
// ad_* jobs, on the blocks of zones; a block with a page under way is waited for, retired ones stay as they are:
//   AD_SWAP    the two zones exchange their physical blocks; both are blank afterwards. So is a block whose partner
//              is retired, but it stays where it is. No read of the zones may be under way, its look-up could find the
//              block of the other zone: hbf_csr_job holds new reads back and waits for the older ones before
//   AD_ERASE   first part: all blocks of the zones are blank. Second part: every block that could hold data nobody can
//              read any more is erased, one per plane at a time: free ones, blank ones, bad ones that were good once.
//              What was erased this way and not used since is left alone by the next AD_ERASE (until the next reset)
//   AD_CLEAR   forgets the lost pages of the blocks, bad ones stay bad
//   AD_FREE    (3) ends rewrites that will not go on: `old` is free again, nothing is left behind `next`
// lv_* events: EV_REFRESH (code 5, info 1), EV_RETIRE (code 8, info 1), EV_SPARE (code 0: last spare block of the
//   plane gone; code 1: rewrite in place although KEEP is on, no block was free), EV_ERASE (failed erase of a job:
//   code 2 of a good block, 3 of a bad one), EV_JOB (code = ad_status). Failed programs and erases of writes are
//   reported by the write path.
`default_nettype none
module hbf_blk
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes, 4..8; PL_LG + BLK_LG + LB_W is 23 at most (PAGE_W)
    parameter int BLK_LG = 10,                  // pages of a block, 3..10
    parameter int LB_W   = 6,                   // 2**LB_W blocks of a plane that the host sees, 3..6
    parameter int SPARES = 4,                   // blocks behind them; the next one belongs to hbf_boot
    parameter int ZB_LG  = 1                    // 2**ZB_LG blocks of every plane make a zone
) (
    input  wire                             clk,
    input  wire                             rst_n,
    output logic                            idle,       // no question, report or job under way (for `quiet` of hbf_boot)

    // settings, may change at any time
    input  wire  [1:0]                      cfg_wls,        // 10: the host levels the wear, else the base die does
    input  wire                             cfg_keep,       // the old block stays readable while it is rewritten
    input  wire  [RDC_W-1:0]                cfg_rd_limit,   // more reads than this: refresh the block
    input  wire  [1:0]                      cfg_lost_limit, // no new contents into a block that has lost so many pages; 0: no limit

    // flags for the read path, one cycle later
    input  wire                             lk_valid,
    input  wire  [PAGE_W-BLK_LG-1:0]        lk_block,
    output logic                            lk_retired,     // also for blocks outside the capacity
    output logic                            lk_over,
    output logic                            lk_blank,       // holds nothing: 0x7 without a sense
    // page lost at the last stage. At most one per 16 cycles and core-die channel in the long run (a page takes 32).
    // ue_retire is always 0
    input  wire  [1:0]                      ue_valid,
    input  wire  [1:0][PAGE_W-1:0]          ue_page,
    output logic [1:0]                      ue_retire,
    // hbf_cmd: where is this page? exactly 2 cycles later
    input  wire  [1:0]                      mp_valid,
    input  wire  [1:0][LB_W+PL_LG-1:0]      mp_block,
    input  wire  [1:0][BLK_LG-1:0]          mp_page,
    output logic [1:0][PB_W-1:0]            mr_phys,
    // hbf_cmd: one more read of this block
    input  wire  [1:0]                      ev_valid,
    output logic [1:0]                      ev_ready,
    input  wire  [1:0][LB_W+PL_LG-1:0]      ev_block,
    input  wire  [1:0][PB_W-1:0]            ev_phys,

    // write path: questions and reports, see above
    input  wire                             wb_valid,
    output logic                            wb_ready,
    input  wire  [2:0]                      wb_op,          // WB_*
    input  wire  [LB_W+PL_LG-1:0]           wb_block,
    input  wire  [BLK_LG-1:0]               wb_page,
    output logic                            wa_valid,
    output logic [3:0]                      wa_status,
    output logic [2:0]                      wa_info,
    output logic [PB_W-1:0]                 wa_phys,
    output logic                            wa_erase,
    output logic [NEXT_W-1:0]               wa_next,
    // write path: erase this block; at most one per plane is under way
    output logic                            er_valid,
    input  wire                             er_ready,
    output logic [PL_LG-1:0]                er_plane,
    output logic [PB_W-1:0]                 er_phys,
    input  wire                             ed_valid,       // one cycle
    input  wire  [PL_LG-1:0]                ed_plane,
    input  wire                             ed_fail,
    // write path: contents of this block of the host are gone (AD_SWAP, AD_ERASE, AD_FREE). ib_ready says: waiting
    // units of the block are dropped, and its pages have been taken out of the read buffers
    output logic                            ib_valid,
    input  wire                             ib_ready,
    output logic [LB_W+PL_LG-1:0]           ib_block,

    // jobs of ADMIN commands. The others are also taken while an AD_ERASE runs, after its first part
    input  wire                             ad_valid,
    output logic                            ad_ready,
    input  wire  [1:0]                      ad_op,          // AD_*, 3 AD_FREE
    input  wire  [ZN_W-1:0]                 ad_a,           // AD_SWAP: the two zones
    input  wire  [ZN_W-1:0]                 ad_b,
    input  wire  [ZONES-1:0]                ad_zones,       // the others: one bit per zone
    output logic                            ad_done,        // one cycle, with ad_status
    output logic [1:0]                      ad_dop,         // which job is done
    output logic [3:0]                      ad_status,      // 0 good, 1 no such zone, 2 a block could not be erased and is out
                                                            // of use now, 3 only blocks that were already could not, 4 cut short
    output logic                            ad_busy,        // an AD_ERASE runs
    output logic [15:0]                     ad_left,        // blocks it has not dealt with yet; stays after the end
    input  wire                             ad_stop,        // level (stop_req): AD_ERASE ends after the erases under way
    // bitmap of retired blocks: block = {bm_idx, bit}; bits outside the capacity are 1
    input  wire                             bm_req,         // level until bm_ack
    input  wire  [7:0]                      bm_idx,
    output logic                            bm_ack,         // one cycle, with bm_data
    output logic [511:0]                    bm_data,
    // table entries of a block and of the physical block behind it
    input  wire                             bq_req,         // level until bq_ack
    input  wire  [LB_W+PL_LG-1:0]           bq_block,
    output logic                            bq_ack,         // one cycle, with the entries
    output map_t                            bq_map,
    output phy_t                            bq_phy,

    // hbf_boot: tables; sel 0 map_t, 1 phy_t, right-aligned; addr = {block, plane}; answers in order. Writes only while
    // own = 1; reads at any time, beside the traffic: up to some hundred cycles each
    input  wire                             own,
    input  wire                             tb_valid,
    output logic                            tb_ready,
    input  wire                             tb_we,
    input  wire                             tb_sel,
    input  wire  [LB_W+PL_LG:0]             tb_addr,
    input  wire  [39:0]                     tb_wdata,
    output logic                            tb_rvalid,
    output logic [39:0]                     tb_rdata,
    // after every start: entries with `busy` become `failed`, blocks that nobody points to become free, st_* are counted
    input  wire                             walk,           // level until walk_done
    output logic                            walk_done,      // one cycle
    output logic                            tab_dirty,      // one cycle: a block has become bad or retired, to be saved

    // events for hbf_log
    output logic                            lv_valid,
    input  wire                             lv_ready,
    output event_t                          lv_event,

    // numbers, right after the first walk
    output logic [31:0]                     st_pec_sum,     // erase cycles of all blocks that are not bad
    output logic [15:0]                     st_pec_max,     // most erase cycles any block has had, bad ones as well
    output logic [31:0]                     st_avg,         // st_pec_sum / blocks that are not bad, rounded down
    output logic [15:0]                     st_retired,     // blocks of the host
    output logic [15:0]                     st_bad,         // physical blocks
    output logic [2:0]                      st_spare_min    // spare blocks of the plane with the fewest, 7: or more
);
    localparam int B_W = LB_W + PL_LG;
    localparam int X_W = $clog2(SPARES + 1);        // spares and the block of hbf_boot
    localparam int J_W = LB_W + 5 * PB_W + BLK_LG + 3;      // what is kept per plane

    logic                           map_re, map_we, fl_re, pst_re, pst_we, plr_re, plr_we, map_c, fl_c, pst_c;
    logic [B_W-1:0]                 map_ra, map_wa, fl_ra;
    map_t                           map_rd, map_wd;
    logic [2:0]                     fl_rd;
    logic [1:0]                     mpl_re, rdc_re, rdc_we;
    logic [1:0][B_W-2:0]            mpl_ra;
    logic [1:0][25:0]               mpl_rd;
    logic [1:0][2:0]                fl_q;
    map_t [1:0]                     map_q;
    logic [1:0][PEC_W+4:0]          pst_q;
    logic [PB_W+PL_LG-1:0]          pst_ra, pst_wa;
    logic [PEC_W+4:0]               pst_rd, pst_wd;
    logic [PL_LG-1:0]               plr_ra, plr_wa;
    logic [J_W-1:0]                 plr_rd, plr_wd;
    logic [1:0][PB_W+PL_LG-2:0]     rdc_ra, rdc_wa;
    logic [1:0][RDC_W-1:0]          rdc_rd, rdc_wd;

    assign ue_retire = '0;
    // the settings come from far away and may change at any time, so one cycle later is as good
    logic [1:0]                     q_wls, q_lost_limit;
    logic                           q_keep;
    logic [RDC_W-1:0]               q_rd_limit;
    always_ff @(posedge clk) {q_wls, q_keep, q_rd_limit, q_lost_limit} <= {cfg_wls, cfg_keep, cfg_rd_limit, cfg_lost_limit};
    hbf_blk_core #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .ZB_LG(ZB_LG)) u_core (
        .*, .cfg_wls(q_wls), .cfg_keep(q_keep), .cfg_rd_limit(q_rd_limit), .cfg_lost_limit(q_lost_limit));

    // one word per plane
    ram_1r1w #(.AW(PL_LG), .DW(J_W)) u_plr (.clk, .we(plr_we), .waddr(plr_wa), .wdata(plr_wd), .re(plr_re), .raddr(plr_ra), .rdata(plr_rd));

    // everything else twice, for even and odd planes: a look-up per core-die channel, and no RAM deeper than 4,096 words
    always_ff @(posedge clk) begin
        if (map_re) map_c <= map_ra[0];
        if (fl_re)  fl_c  <= fl_ra[0];
        if (pst_re) pst_c <= pst_ra[0];
    end
    assign map_rd = map_q[map_c];
    assign fl_rd  = fl_q[fl_c];
    assign pst_rd = pst_q[pst_c];
    for (genvar c = 0; c < 2; c++) begin : ch
        // the table, and copies of parts of it with a read port of their own
        logic           t_we;
        logic [B_W-2:0] t_wa;
        assign t_we = map_we && map_wa[0] == 1'(c);
        assign t_wa = {map_wa[B_W-1:PL_LG], map_wa[PL_LG-1:1]};
        ram_1r1w #(.AW(B_W-1), .DW($bits(map_t))) u_map (
            .clk, .we(t_we), .waddr(t_wa), .wdata(map_wd),
            .re(map_re && map_ra[0] == 1'(c)), .raddr({map_ra[B_W-1:PL_LG], map_ra[PL_LG-1:1]}), .rdata(map_q[c]));
        ram_1r1w #(.AW(B_W-1), .DW(3)) u_fl (
            .clk, .we(t_we), .waddr(t_wa), .wdata({map_wd.retired, map_wd.over, map_wd.blank}),
            .re(fl_re && fl_ra[0] == 1'(c)), .raddr({fl_ra[B_W-1:PL_LG], fl_ra[PL_LG-1:1]}), .rdata(fl_q[c]));
        ram_1r1w #(.AW(B_W-1), .DW(26)) u_mpl (
            .clk, .we(t_we), .waddr(t_wa), .wdata({map_wd.keep, map_wd.next, map_wd.phys, map_wd.old}),
            .re(mpl_re[c]), .raddr(mpl_ra[c]), .rdata(mpl_rd[c]));
        // physical blocks
        hbf_blk_ram #(.P_W(PL_LG-1), .LB_W(LB_W), .X_W(X_W), .PB_W(PB_W), .DW(PEC_W+5)) u_pst (
            .clk, .we(pst_we && pst_wa[0] == 1'(c)), .waddr({pst_wa[PB_W+PL_LG-1:PL_LG], pst_wa[PL_LG-1:1]}), .wdata(pst_wd),
            .re(pst_re && pst_ra[0] == 1'(c)), .raddr({pst_ra[PB_W+PL_LG-1:PL_LG], pst_ra[PL_LG-1:1]}), .rdata(pst_q[c]));
        hbf_blk_ram #(.P_W(PL_LG-1), .LB_W(LB_W), .X_W(X_W), .PB_W(PB_W), .DW(RDC_W)) u_rdc (
            .clk, .we(rdc_we[c]), .waddr(rdc_wa[c]), .wdata(rdc_wd[c]), .re(rdc_re[c]), .raddr(rdc_ra[c]), .rdata(rdc_rd[c]));
    end
endmodule
`default_nettype wire
