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
// SENSE was taken, np_data for at least one cycle between two pages.
//
// What the write path must keep to: to use a plane raise wr_busy, wait 4 cycles, then until
// rd_lat of the plane is low. From then on reads start no sense there and leave the latches
// alone, until wr_busy falls again. Whoever needs older reads to finish first waits for
// rd_pend before that. inv_* takes a page out of the cache, or with inv_block every page of its block: it
// has to come after the last moment at which the old contents could still be sensed. Reads under way keep
// the old data.
// For a page with pw_hit = 1 nothing is sensed, all its beats get 0xA. With pw_part = 1 as well, 32 pairs of
// beats have to follow on fw_* for the page buffer pw_tag; only those without fw_there get 0xA (5.4.3).
`default_nettype none
module hbf_rd_core
    import hbf_pkg::*;
#(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes that sense independently, 4..8
    parameter int BLK_LG = 10,                  // pages of a plane that are erased together, 4 MiB
    parameter int LST_LG = PL_LG - 1,           // 2**LST_LG lists of 64 waiting commands per port
    parameter bit SCR    = 1                    // the data in the array are scrambled with hbf_scr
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

    // read counters and retired blocks: question, answer one cycle later
    output logic                            lk_valid,
    output logic [PAGE_W-BLK_LG-1:0]        lk_block,       // {row / block size, plane}
    input  wire                             lk_retired,
    input  wire                             lk_over,        // read more often than the threshold: 0x5 with good data
    input  wire                             lk_blank,       // nothing in it: 0x7 without a sense
    output logic                            ev_sense,       // one more read of ev_block
    output logic [PAGE_W-BLK_LG-1:0]        ev_block,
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
    input  wire  [1:0][2*CW_W-1:0]          nq_data
);
    localparam int NP    = 1 << (PL_LG - 2);    // planes of a group
    localparam int ROW_W = PAGE_W - PL_LG;
    localparam int TAG_W = 7;                   // four pages of 32 pairs under way per core-die channel
    localparam int LS_W  = ID_W + 1 + 2*BEAT_W;
    typedef logic [PL_LG-2:0] b_t;              // page buffer of a group: {plane in the group, entry}

    // ------------------------------------------------------------ wires between the units
    logic                       refuse, shut, gather, go_all;
    logic [3:0]                 quiet, p_idle;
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

    logic [1:0][1:0]            fe_valid, dd_valid;
    b_t   [1:0]                 fe_b, dd_b;
    logic [1:0][4:0]            fe_pair;
    logic [1:0]                 fe_bad, fe_copy, cp_take;
    logic [1:0][1:0][513:0]     fe_data;

    logic [3:0][2*NP-1:0]       pgo;
    logic [3:0]                 fl_act;
    b_t   [3:0]                 fl_b;
    logic [3:0][4:0]            fl_pos;

    assign idle  = (&p_idle) && rd_pend == '0;
    assign nc_op = {2{OP_SENSE}};
    assign fw_ready = |cp_take;

    // ------------------------------------------------------------ ports
    for (genvar p = 0; p < 4; p++) begin : port
        logic                       id_re, id_ar_we, id_r_we, ls_we, ls_re;
        logic [ID_W-6:0]            id_raddr, id_ar_waddr, id_r_waddr;
        logic [31:0]                id_ar_q, id_r_q, id_ar_wmask, id_ar_wdata, id_r_wmask, id_r_wdata;
        logic [LST_LG+BEAT_W-1:0]   ls_waddr, ls_raddr;
        logic [LS_W-1:0]            ls_wdata, ls_rdata;
        hbf_rd_port #(.PL_LG(PL_LG), .LST_LG(LST_LG)) u_port (
            .clk, .rst_n, .cfg_retry_host, .cfg_max_lvl, .refuse, .shut, .quiet(quiet[p]), .idle(p_idle[p]),
            .ar_valid(ar_valid[p]), .ar_ready(ar_ready[p]), .ar_id(ar_id[p]), .ar_addr(ar_addr[p]),
            .ar_len(ar_len[p]), .ar_user(ar_user[p]),
            .r_valid(r_valid[p]), .r_ready(r_ready[p]), .r_id(r_id[p]), .r_data(r_data[p]), .r_resp(r_resp[p]),
            .r_last(r_last[p]), .r_user(r_user[p]),
            .id_re, .id_raddr, .id_ar_q, .id_r_q, .id_ar_we, .id_ar_waddr, .id_ar_wmask, .id_ar_wdata,
            .id_r_we, .id_r_waddr, .id_r_wmask, .id_r_wdata,
            .lq_valid(lq_valid[p]), .lq_ready(lq_ready[p]), .lq_page(lq_page[p]), .lq_stage(lq_stage[p]),
            .lq_batch(lq_batch[p]), .lr_valid(lr_valid[p]), .lr_ok(lr_ok[p]), .lr_e(lr_e[p]),
            .ls_we, .ls_waddr, .ls_wdata, .ls_re, .ls_raddr, .ls_rdata,
            .pgo, .fl_act, .fl_b, .fl_pos,
            .bq_valid(bq_valid[p]), .bq_ready(bq_ready[p]), .bq_b(bq_b[p]), .bq_beat(bq_beat[p]), .bq_last(bq_last[p]),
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
        a_ram: assert property (@(posedge clk) disable iff (!rst_n)
                                !(ls_we && ls_re && ls_waddr == ls_raddr) && !(id_ar_we && id_re && id_ar_waddr == id_raddr) &&
                                !(id_r_we && id_re && id_r_waddr == id_raddr)) else $error("a word is read while it is written");
        /* verilator lint_on SYNCASYNCNET */
`endif
    end

    hbf_rd_xbar #(.PL_LG(PL_LG)) u_xbar (
        .clk, .rst_n, .lq_valid, .lq_ready, .lq_page, .lq_stage, .lq_batch, .inv_valid, .inv_page, .inv_block,
        .l1_valid, .l1_inv, .l1_blk, .lr_void, .l1_port, .l1_page, .l1_stage, .l1_batch,
        .la_valid, .la_ok, .la_e, .la_port, .lr_valid, .lr_ok, .lr_e,
        .bq_valid, .bq_ready, .bq_b, .bq_beat, .bq_last, .pb_re, .pb_raddr, .pb_rdata,
        .g1_valid, .g1_b, .g1_last, .g2_info, .bd_data, .bd_st, .bd_info);

    // ------------------------------------------------------------ groups of planes
    for (genvar g = 0; g < 4; g++) begin : grp
        localparam int C = g % 2, H = g / 2;    // core-die channel, and which of its two groups
        logic [NP-1:0] g_idle, g_data, g_wrb, g_pend, g_lat;
        for (genvar i = 0; i < NP; i++) begin : pl
            assign g_idle[i]        = np_idle[4*i+g];
            assign g_data[i]        = np_data[4*i+g];
            assign g_wrb[i]         = wr_busy[4*i+g];
            assign rd_pend[4*i+g]   = g_pend[i];
            assign rd_lat[4*i+g]    = g_lat[i];
        end
        hbf_rd_dir #(.PL_LG(PL_LG), .BLK_LG(BLK_LG)) u_dir (
            .clk, .rst_n, .cfg_retry_host, .cfg_max_lvl, .cfg_gather(gather), .go_all,
            .any_held(any_held[g]), .ev_batch(ev_batch[g]),
            .l1_valid(l1_valid[g]), .l1_inv(l1_inv[g]), .l1_blk(l1_blk[g]), .lr_void, .l1_port(l1_port[g]),
            .l1_page(l1_page[g]), .l1_stage(l1_stage[g]), .l1_batch(l1_batch[g]),
            .la_valid(la_valid[g]), .la_ok(la_ok[g]), .la_e(la_e[g]), .la_port(la_port[g]),
            .g1_valid(g1_valid[g]), .g1_b(g1_b[g]), .g1_last(g1_last[g]), .g2_info(g2_info[g]),
            .np_idle(g_idle), .np_data(g_data), .wr_busy(g_wrb), .rd_pend(g_pend), .rd_lat(g_lat),
            .ck_valid(ck_valid[g]), .ck_b(ck_b[g]), .ck_row(ck_row[g]), .ck_take(ck_take[g]),
            .kr_valid(kr_valid[g]), .kr_b, .kr_retired(lk_retired), .kr_over(lk_over),
            .kr_blank(lk_blank), .kr_pend(pw_hit), .kr_part(pw_part),
            .sn_valid(sn_valid[g]), .sn_b(sn_b[g]), .sn_row(sn_row[g]), .sn_lvl(sn_lvl[g]), .sn_take(sn_take[g]),
            .xf_valid(xf_valid[g]), .xf_b(xf_b[g]), .xf_row(xf_row[g]), .xf_lvl(xf_lvl[g]), .xf_take(xf_take[g]),
            .fe_valid(fe_valid[C][H]), .fe_b(fe_b[C]), .fe_pair(fe_pair[C]), .fe_bad(fe_bad[C]), .fe_copy(fe_copy[C]),
            .dd_valid(dd_valid[C][H]), .dd_retire(ue_retire[C]), .dd_b(dd_b[C]),
            .pgo(pgo[g]), .fl_act(fl_act[g]), .fl_b(fl_b[g]), .fl_pos(fl_pos[g]));
        for (genvar h = 0; h < 2; h++) begin : half
            ram_1r1w #(.AW(PL_LG+4), .DW(514)) u_buf (
                .clk, .we(fe_valid[C][H]), .waddr({fe_b[C], fe_pair[C]}), .wdata(fe_data[C][h]),
                .re(pb_re[g][h]), .raddr(pb_raddr[g]), .rdata(pb_rdata[g][h]));
        end
`ifndef SYNTHESIS
        /* verilator lint_off SYNCASYNCNET */
        a_ram: assert property (@(posedge clk) disable iff (!rst_n)
                                !(fe_valid[C][H] && |pb_re[g] && {fe_b[C], fe_pair[C]} == pb_raddr[g]))
            else $error("a word is read while it is written");
        /* verilator lint_on SYNCASYNCNET */
`endif
    end

    hbf_rd_sense #(.PL_LG(PL_LG), .BLK_LG(BLK_LG)) u_sense (
        .clk, .rst_n, .cfg_batch_wait, .cfg_thr_gap, .thr_severe, .quiet, .refuse, .shut,
        .any_held, .ev_batch, .cfg_gather(gather), .go_all,
        .ck_valid, .ck_b, .ck_row, .ck_take, .lk_valid, .lk_block, .lk_page(pw_page), .lk_tag(pw_tag),
        .kr_valid, .kr_b,
        .sn_valid, .sn_b, .sn_row, .sn_lvl, .sn_take,
        .nc_valid, .nc_ready, .nc_plane, .nc_row, .nc_lvl, .ev_sense, .ev_block);

    // ------------------------------------------------------------ core-die channels
    for (genvar c = 0; c < 2; c++) begin : cd
        logic                   dc_v, dq_v;
        logic [TAG_W-1:0]       dc_tag, dq_tag;
        logic [1:0]             dq_vi, dq_uecc, dq_erased;
        logic [1:0][TAG_W-1:0]  dq_tagi;
        logic [1:0][CW_W-1:0]   dc_code;
        logic [1:0][511:0]      dq_data;
        logic [1:0][2:0]        dq_ncorr;
        assign dq_v   = dq_vi[0];               // both decoders walk in step
        assign dq_tag = dq_tagi[0];
        hbf_rd_fill #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .SL_LG(TAG_W-5), .SCR(SCR)) u_fill (
            .clk, .rst_n, .ch(1'(c)), .cfg_max_lvl, .cfg_cecc_thr,
            .xf_valid({xf_valid[c+2], xf_valid[c]}), .xf_b({xf_b[c+2], xf_b[c]}), .xf_row({xf_row[c+2], xf_row[c]}),
            .xf_lvl({xf_lvl[c+2], xf_lvl[c]}), .xf_take({xf_take[c+2], xf_take[c]}),
            .nd_valid(nd_valid[c]), .nd_plane(nd_plane[c]), .nd_beat(nd_beat[c]), .nd_free(nd_free[c]),
            .nq_valid(nq_valid[c]), .nq_data(nq_data[c]),
            .dc_v, .dc_tag, .dc_code, .dq_v, .dq_tag, .dq_data, .dq_ncorr, .dq_uecc, .dq_erased,
            .cp_valid(fw_valid && fw_tag[0] == 1'(c)), .cp_h(fw_tag[1]), .cp_b(fw_tag[PL_LG:2]), .cp_pair(fw_pair),
            .cp_there(fw_there), .cp_data(fw_data), .cp_take(cp_take[c]),
            .fe_valid(fe_valid[c]), .fe_b(fe_b[c]), .fe_pair(fe_pair[c]), .fe_bad(fe_bad[c]), .fe_copy(fe_copy[c]), .fe_data(fe_data[c]),
            .ue_valid(ue_valid[c]), .ue_page(ue_page[c]), .dd_valid(dd_valid[c]), .dd_b(dd_b[c]),
            .pe_valid(pe_valid[c]), .pe_page(pe_page[c]), .pe_lvl(pe_lvl[c]), .pe_ncorr(pe_ncorr[c]),
            .pe_uecc(pe_uecc[c]), .pe_erased(pe_erased[c]));
        for (genvar w = 0; w < 2; w++) begin : dec
            hbf_ecc_dec #(.TAG_W(TAG_W)) u_dec (
                .clk, .rst_n, .v(dc_v), .tag(dc_tag), .code(dc_code[w]),
                .o_v(dq_vi[w]), .o_tag(dq_tagi[w]), .o_data(dq_data[w]), .o_ncorr(dq_ncorr[w]),
                .o_uecc(dq_uecc[w]), .o_erased(dq_erased[w]));
        end
    end
endmodule
`default_nettype wire
