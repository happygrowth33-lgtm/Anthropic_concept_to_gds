// Write path of an HBF channel with the core dies behind it, for functional tests.
//
//   4 players (AW, W, B) -> hbf_wr_core -> hbf_cmd -> hbf_pins -> nand_full
//                           blk_model, rd_model, and a stand-in for hbf_boot that borrows planes
//
// The players take their commands from files, one per port, and put them on AW as fast as they are taken; the beats of a
// burst follow after `hold` cycles, never before its command was accepted (hbf_route does the same). Beat i of command
// number n is pattern(n, i), a pattern that Python knows. Everything that happens goes to one log file, which ref_wr.py
// reads: first letter = what, then the cycle.
`default_nettype none
// where the RTL is: with a finished netlist beside it (GL in run.py) one level deeper
`ifndef CTL
`define CTL u_dut.u_ctl
`endif
`ifndef DIR
`define DIR `CTL.u_dir
`endif
`ifndef DAT
`define DAT u_dut.u_dat
`endif
`ifdef WITH_DAT
`define LEND_GAP 16
`else
`define LEND_GAP 0
`endif
module tb_hbf_wr
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 3,
    parameter int LB_W   = 3,
    parameter int UN_LG  = 6,
    parameter int CM_LG  = 10,
    parameter int OID_W  = 12,
    parameter int STAGES = 0,
    parameter int TDL    = 8
) (
    input  wire                         clk,
    input  wire                         rst_n,
    // settings of the write path
    input  wire  [7:0]                  cfg_max_units, cfg_max_prog, cfg_max_erase,
    input  wire  [31:0]                 cfg_t_collect,
    input  wire                         cfg_severe, stop, flush,
    // the core dies
    input  wire  [31:0]                 cfg_tprog, cfg_ters,
    input  wire  [15:0]                 cfg_tr,
    input  wire  [9:0]                  cfg_pfail_pm, cfg_nstall_pm,
    input  wire                         bk_valid,       // back door
    input  wire  [2:0]                  bk_op,
    input  wire  [PB_W+BLK_LG+PL_LG-1:0] bk_page,
    // the models
    input  wire  [15:0]                 cfg_lat,
    input  wire  [9:0]                  cfg_later_pm, cfg_lost_pm, cfg_er_pm, cfg_ib_pm, cfg_lend_pm, cfg_westall_pm,
    input  wire                         ib_go, retire_go, lend_go,
    input  wire  [PL_LG-1:0]            lend_plane,
    input  wire  [LB_W+PL_LG-1:0]       ib_which,
    input  wire  [9:0]                  cfg_pw_pm, cfg_occ_pm, cfg_fstall_pm,
    input  wire  [31:0]                 cfg_occ_len,
    input  wire                         look_go, occ_go,
    input  wire  [PAGE_W-1:0]           look_page,
    input  wire  [PL_LG-1:0]            occ_plane,
    input  wire  [9:0]                  cfg_pend_pm,
    input  wire  [31:0]                 cfg_turn,
    input  wire                         pend_go,
    input  wire  [PL_LG-1:0]            pend_plane,
    // the players
    input  wire  [9:0]                  cfg_wstall_pm, cfg_bstall_pm,
    input  wire  [3:0]                  cfg_bhold,      // BREADY of a port stays low
    input  wire                         go,             // play the files
    input  wire                         note,           // new log file with this number, the old one is complete
    input  wire  [31:0]                 note_n,
    input  wire                         dump_go,        // write what the array holds into the log
    output logic                        done,           // files played, everything answered
    output logic                        quiet,          // and nobody has anything to do
    output logic                        dumped,
    output logic [31:0]                 n_aw, n_b, n_wl,
    output logic [47:0]                 now,
    output logic                        up,
    output logic [31:0]                 st_units, st_pages, st_erases
);
    localparam int NP = 1 << PL_LG;
    localparam int NB = 1 << (LB_W + PL_LG);
    logic began, rst_i;
    initial began = 1'b0;
    always @(posedge clk or negedge rst_n) if (!rst_n) began <= 1'b1;
    assign rst_i = rst_n && began;
    // Behind a netlist the reset needs some edges to reach the blocks inside; until then their assertions would judge registers with random contents.
    initial $assertoff;
    always @(posedge clk) if (now == 48'd2) $asserton;

    logic [3:0]                 aw_valid, aw_ready, w_valid, w_ready, w_last, b_valid, b_ready;
    logic [3:0][ID_W-1:0]       aw_id, b_id;
    logic [3:0][ADDR_W-1:0]     aw_addr;
    logic [3:0][7:0]            aw_len;
    logic [3:0][USER_W-1:0]     aw_user, b_user;
    logic [3:0][511:0]          w_data, w_real;
    logic [3:0][2:0]            b_resp;
    logic                       wr_idle, pw_valid, pw_hit, pw_part, fw_valid, fw_ready, inv_valid, inv_block;
    logic [PAGE_W-1:0]          pw_page, inv_page;
    logic [PL_LG:0]             pw_tag, fw_tag;
    logic [4:0]                 fw_pair;
    logic [1:0]                 fw_there;
    logic [1:0][511:0]          fw_data;
    logic [NP-1:0]              wr_busy, rd_lat, rd_pend, np_idle_o;
    logic                       wb_valid, wb_ready, wa_valid, wa_erase, er_valid, er_ready, ed_valid, ed_fail, ib_valid, ib_ready;
    logic [2:0]                 wb_op, wa_info;
    logic [3:0]                 wa_status;
    logic [LB_W+PL_LG-1:0]      wb_block, ib_block, nx_block;
    logic [BLK_LG-1:0]          wb_page;
    logic [PB_W-1:0]            wa_phys, er_phys;
    logic [NEXT_W-1:0]          wa_next;
    logic [PL_LG-1:0]           er_plane, ed_plane, lp_plane;
    logic                       lp_req, lp_gnt, we_valid, we_ready;
    event_t                     we_event;
    logic [1:0]                 wc_valid, wc_ready, wi_valid;
    logic [1:0][2:0]            wc_op;
    logic [1:0][PL_LG-1:0]      wc_plane, wi_plane;
    logic [1:0][PB_W+BLK_LG-1:0] wc_row;
    logic [1:0][4:0]            wi_beat;
    logic [1:0][2*CW_W-1:0]     wi_data;
    logic [NP-1:0]              l_np_idle, l_np_fail, l_np_data;

`ifndef WITH_DAT
    hbf_wr_core #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG), .CM_LG(CM_LG), .OID_W(OID_W)) u_dut (
        .clk, .rst_n(rst_i), .wr_idle, .cfg_max_units, .cfg_t_collect, .cfg_max_prog, .cfg_max_erase, .cfg_severe, .stop, .flush,
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid, .w_ready, .w_data, .w_last,
        .b_valid, .b_ready, .b_id, .b_resp, .b_user,
        .pw_valid, .pw_page, .pw_tag, .pw_hit, .pw_part, .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data,
        .inv_valid, .inv_page, .inv_block, .wr_busy, .rd_lat, .rd_pend,
        .wb_valid, .wb_ready, .wb_op, .wb_block, .wb_page, .wa_valid, .wa_status, .wa_info, .wa_phys, .wa_erase, .wa_next,
        .er_valid, .er_ready, .er_plane, .er_phys, .ed_valid, .ed_plane, .ed_fail, .ib_valid, .ib_ready, .ib_block,
        .lp_req, .lp_plane, .lp_gnt,
        .wc_valid, .wc_ready, .wc_op, .wc_plane, .wc_row, .wi_valid, .wi_plane, .wi_beat, .wi_data,
        .np_idle(np_idle_o), .np_fail(l_np_fail), .we_valid, .we_ready, .we_event, .st_units, .st_pages, .st_erases);
`endif
    assign up = `CTL.up;

    // ------------------------------------------------------------ models and the way to the core dies
    int                         fd;
    logic [1:0]                 rc_valid, rc_ready, rd_valid, rd_free, bc_valid, bc_ready, bi_ready, mp_valid, ev_valid;
    logic [1:0][2:0]            rc_op, rc_lvl, bc_op;
    logic [1:0][PL_LG-1:0]      rc_plane, rd_plane, bc_plane;
    logic [1:0][PAGE_W-PL_LG-1:0] rc_row;
    logic [1:0][4:0]            rd_beat;
    logic [1:0][PB_W+BLK_LG-1:0] bc_row;
    logic [1:0][LB_W+PL_LG-1:0] mp_block, ev_block;
    logic [1:0][BLK_LG-1:0]     mp_page;
    logic [1:0][PB_W-1:0]       mr_phys, ev_phys;
    logic                       cmd_idle, blk_idle, rd_idle, lend_idle;
    int                         nx_next;
    blk_model #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) u_blk (
        .clk, .rst_n(rst_i), .now, .fd, .cfg_lat, .cfg_later_pm, .cfg_lost_pm, .cfg_er_pm, .cfg_ib_pm, .ib_go, .ib_which, .retire_go,
        .wb_valid, .wb_ready, .wb_op, .wb_block, .wb_page, .wa_valid, .wa_status, .wa_info, .wa_phys, .wa_erase, .wa_next,
        .er_valid, .er_ready, .er_plane, .er_phys, .ed_valid, .ed_plane, .ed_fail, .ib_valid, .ib_ready, .ib_block,
        .mp_valid, .mp_block, .mr_phys, .idle(blk_idle));
    assign nx_next = u_blk.retired[nx_block] ? -1 : u_blk.next[nx_block];
    rd_model #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) u_rd (
        .clk, .rst_n(rst_i), .now, .fd, .cfg_pw_pm, .cfg_occ_pm, .cfg_occ_len, .cfg_fstall_pm, .look_go, .look_page, .occ_go, .occ_plane,
        .cfg_pend_pm, .cfg_turn, .pend_go, .pend_plane, .aw_take(aw_valid & aw_ready), .aw_addr,
        .pw_valid, .pw_page, .pw_tag, .pw_hit, .pw_part, .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data,
        .inv_valid, .inv_page, .inv_block, .wr_busy, .rd_lat, .rd_pend,
        .rc_valid, .rc_ready, .rc_op, .rc_plane, .rc_row, .rc_lvl, .rd_valid, .rd_plane, .rd_beat, .rd_free,
        .np_idle(np_idle_o), .np_data(l_np_data), .nq_valid(l_nq_valid), .nq_data(l_nq_data), .nx_block, .nx_next, .idle(rd_idle));

    logic [1:0]                 l_nc_valid, l_nc_ready, l_nd_valid, l_nd_free, l_nq_valid, l_ni_valid, l_nr_ready;
    logic [1:0][2:0]            l_nc_op, l_nc_lvl;
    logic [1:0][PL_LG-1:0]      l_nc_plane, l_nd_plane, l_ni_plane;
    logic [1:0][PB_W+BLK_LG-1:0] l_nc_row;
    logic [1:0][4:0]            l_nd_beat, l_ni_beat;
    logic [1:0][2*CW_W-1:0]     l_nq_data, l_ni_data;
    logic [2*CW_W-1:0]          ni_one;                     // hbf_cmd has one register for both core-die channels
    assign l_ni_data = {2{ni_one}};
`ifdef WITH_DAT
    // the parts of the layout: hbf_wr_ctl and hbf_dat, which has hbf_cmd inside
    dut_dat #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG), .CM_LG(CM_LG), .OID_W(OID_W)) u_dut (
        .rst_n(rst_i), .idle(cmd_idle), .ev_ready(2'b11), .nr_ready(l_nr_ready), .nq_valid(l_nq_valid),
        .np_idle(l_np_idle), .np_data(l_np_data), .np_fail(l_np_fail),
        .nc_valid(l_nc_valid), .nc_ready(l_nc_ready), .nc_op(l_nc_op), .nc_plane(l_nc_plane), .nc_row(l_nc_row), .nc_lvl(l_nc_lvl),
        .nd_valid(l_nd_valid), .nd_plane(l_nd_plane), .nd_beat(l_nd_beat), .nd_free(l_nd_free),
        .ni_valid(l_ni_valid), .ni_plane(l_ni_plane), .ni_beat(l_ni_beat), .ni_data(ni_one), .*);
    assign bi_ready = '0;
    assign {wc_valid, wc_ready, wc_op, wc_plane, wc_row} = {`DAT.wc_valid, `DAT.wc_ready, `DAT.wc_op, `DAT.wc_plane, `DAT.wc_row};
    assign {wi_valid, wi_plane, wi_beat, wi_data} = {`DAT.wi_valid, `DAT.wi_plane, `DAT.wi_beat, {2{`DAT.wi_data}}};
`else
    hbf_cmd #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) u_cmd (
        .clk, .rst_n(rst_i), .own(1'b0), .idle(cmd_idle),
        .rc_valid, .rc_ready, .rc_op, .rc_plane, .rc_row, .rc_lvl, .rd_valid, .rd_plane, .rd_beat, .rd_free,
        .wc_valid, .wc_ready, .wc_op, .wc_plane, .wc_row, .wi_valid, .wi_plane, .wi_beat, .wi_data(wi_data[0]),
        .bc_valid, .bc_ready, .bc_op, .bc_plane, .bc_row, .bc_lvl('0), .bd_valid('0), .bd_plane('0), .bd_beat('0), .bd_free('0),
        .bi_valid('0), .bi_ready, .bi_plane('0), .bi_beat('0), .bi_data('0),
        .mp_valid, .mp_block, .mp_page, .mr_phys, .ev_valid, .ev_ready(2'b11), .ev_block, .ev_phys,
        .nc_valid(l_nc_valid), .nc_ready(l_nc_ready), .nc_op(l_nc_op), .nc_plane(l_nc_plane), .nc_row(l_nc_row), .nc_lvl(l_nc_lvl),
        .nd_valid(l_nd_valid), .nd_plane(l_nd_plane), .nd_beat(l_nd_beat), .nd_free(l_nd_free),
        .ni_valid(l_ni_valid), .ni_plane(l_ni_plane), .ni_beat(l_ni_beat), .ni_data(ni_one), .np_idle(l_np_idle), .np_idle_o);
`endif

    logic [1:0]                 nc_valid, nc_ready, nd_valid, nd_free, nq_valid, ni_valid, nr_ready;
    logic [1:0][2:0]            nc_op, nc_lvl;
    logic [1:0][PL_LG-1:0]      nc_plane, nd_plane, ni_plane;
    logic [1:0][PB_W+BLK_LG-1:0] nc_row;
    logic [1:0][4:0]            nd_beat, ni_beat;
    logic [1:0][2*CW_W-1:0]     nq_data, ni_data;
    logic [NP-1:0]              np_idle, np_data, np_fail;
    hbf_pins #(.PL_LG(PL_LG), .ROW_W(PB_W + BLK_LG), .STAGES(STAGES)) u_pins (.clk, .rst_n(rst_i), .*);

    logic                       bk_v;
    logic [2:0]                 bk_o;
    logic [PB_W+BLK_LG+PL_LG-1:0] bk_p;
    logic [4:0]                 bk_b;
    logic [1151:0]              bk_q;
    logic [15:0]                bk_next;
    logic [31:0]                senses, opens;
    logic [47:0]                sense_ns;
    nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(TDL), .MEM_LG(2)) u_nand (
        .clk, .rst_n(rst_i), .cfg_tr, .cfg_tr_blk(16'd0), .cfg_tr_wl(16'd0), .cfg_tprog, .cfg_ters, .cfg_rber(32'd0),
        .cfg_shift_pm(10'd0), .cfg_shift_max(3'd3), .cfg_bad_page(24'hFFFFFF), .cfg_pfail_pm, .cfg_stall_pm(cfg_nstall_pm), .cfg_use_mem(1'b0),
        .cfg_new(1'b1), .cfg_fbad_pm(10'd0), .cfg_trst_up(32'd0), .cfg_trst(32'd0),
        .bk_valid(bk_v), .bk_op(bk_o), .bk_page(bk_p), .bk_beat(bk_b), .bk_data(1152'd1), .bk_q, .bk_next, .nr_ready,
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data,
        .senses, .opens, .sense_ns);

    // ------------------------------------------------------------ hbf_boot borrows a plane and erases its table block
    typedef enum logic [2:0] {L_IDLE, L_REQ, L_CMD, L_RUN, L_GAP} lst_t;
    lst_t                       ls;
    int                         l_n;
    assign lend_idle = ls == L_IDLE;
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            ls       <= L_IDLE;
            lp_req   <= 1'b0;
            bc_valid <= '0;
        end else
            case (ls)
            L_IDLE:                                         // now and then the next one follows at once
                if (lend_go || int'($urandom_range(9999)) < int'(cfg_lend_pm) || (l_n == 0 && cfg_lend_pm != 0 && $urandom_range(1) == 0)) begin
                    ls       <= L_REQ;
                    lp_req   <= 1'b1;
                    lp_plane <= lend_go ? lend_plane : PL_LG'($urandom);
                    l_n      <= lend_go ? -1 : int'($urandom_range(40));
                end else l_n <= -1;
            L_REQ: begin
                if (l_n > 0) l_n <= l_n - 1;
                if (lp_gnt) begin
                    $fwrite(fd, "L %0d %0d\n", now, lp_plane);
                    ls <= L_CMD;
                    bc_valid[lp_plane[0]] <= 1'b1;
                    bc_op    <= {2{OP_ERASE}};
                    bc_plane <= {2{lp_plane}};
                    bc_row   <= {2{PB_W'((1 << LB_W) + 4), BLK_LG'(0)}};
                end else if (l_n == 0 && lp_plane[1]) begin             // some give up before they are served
                    ls     <= L_GAP;
                    lp_req <= 1'b0;
                    l_n    <= `LEND_GAP + int'($urandom_range(12));
                end
            end
            L_CMD: if (|(bc_valid & bc_ready)) begin
                bc_valid <= '0;
                ls       <= L_RUN;
                l_n      <= 3;
            end
            L_RUN: if (l_n > 0) l_n <= l_n - 1;
                   else if (np_idle_o[lp_plane]) begin
                       $fwrite(fd, "l %0d %0d\n", now, lp_plane);
                       lp_req <= 1'b0;
                       ls     <= L_GAP;
                       l_n    <= `LEND_GAP + int'($urandom_range(12));
                   end
`ifdef WITH_DAT
            // registers on the way: like hbf_boot, no new question before lp_gnt has been low for 16 cycles
            L_GAP: if (lp_gnt) l_n <= 16;
                   else if (l_n > 0) l_n <= l_n - 1;
`else
            L_GAP: if (l_n > 0) l_n <= l_n - 1;             // lp_req is low for 2 cycles or more
`endif
                   else ls <= L_IDLE;
            default: ;
            endcase

    // ------------------------------------------------------------ players
    typedef struct packed {
        logic [31:0]        dly;                            // cycles after the command before it; -n: not before n answers
        logic [ID_W-1:0]    id;
        logic [ADDR_W-1:0]  addr;
        logic [7:0]         len;
        logic [USER_W-1:0]  user;
        logic [31:0]        num;                            // of the command: its data
        logic [31:0]        hold;                           // cycles between the command and its first beat
        logic [47:0]        t;                              // accepted in this cycle
    } rec_t;
    rec_t               aq  [4][$], wq [4][$];
    rec_t               ac  [4];
    int                 seen_b;                             // answers
    int                 gap [4], beat [4], wgap [4];
    string              dir;
    function automatic logic [511:0] pattern(input logic [31:0] num, input int i);
        for (int j = 0; j < 16; j++) pattern[32*j +: 32] = (num << 6 | 32'(i)) ^ 32'(j) * 32'h9E37_79B9;
    endfunction
    function automatic void load(input int p);
        int f, n, a, b, c, d, e, h;
        longint x;
        rec_t r;
        f = $fopen($sformatf("%s/cmd%0d.txt", dir, p), "r");
        while (f != 0) begin
            n = $fscanf(f, "%d %d %h %d %d %d %d\n", a, b, x, c, d, e, h);
            if (n != 7) break;
            r = '{dly: a, id: ID_W'(b), addr: ADDR_W'(x), len: 8'(c), user: USER_W'(d), num: e, hold: h, t: '0};
            aq[p].push_back(r);
        end
        if (f != 0) $fclose(f);
    endfunction
    initial begin
        if (!$value$plusargs("dir=%s", dir)) dir = ".";
        fd = $fopen({dir, "/wr0.log"}, "w");
    end
    always @(posedge clk)
        if (note && began) begin
            $fclose(fd);
            fd = $fopen($sformatf("%s/wr%0d.log", dir, note_n), "w");
        end
    always @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            aw_valid <= '0;
            w_valid  <= '0;
            b_ready  <= '0;
            n_aw     <= '0;
            n_b      <= '0;
            n_wl     <= '0;
            for (int p = 0; p < 4; p++) begin
                aq[p].delete();
                wq[p].delete();
                seen_b  = 0;
                gap[p]  = 0;
                beat[p] = 0;
            end
        end else begin
            automatic int na = 0, nb = 0, nw = 0;
            for (int p = 0; p < 4; p++) begin               // answers first: the next command may follow in the cycle after one
                if (b_valid[p] && b_ready[p]) begin
                    $fwrite(fd, "B %0d %0d %0d %0d %0d\n", now, p, b_id[p], b_resp[p], b_user[p]);
                    nb++;
                end
                b_ready[p] <= !cfg_bhold[p] && int'($urandom_range(999)) >= int'(cfg_bstall_pm);
            end
            seen_b += nb;
            for (int p = 0; p < 4; p++) begin
                if (go) load(p);
                // AW
                if (gap[p] > 0) gap[p]--;
                if (aw_valid[p] && aw_ready[p]) begin
                    $fwrite(fd, "A %0d %0d %0d %0h %0d %0d %0d\n", now, p, ac[p].id, ac[p].addr, ac[p].len, ac[p].user, ac[p].num);
                    ac[p].t = now;
                    wq[p].push_back(ac[p]);
                    na++;
                    aw_valid[p] <= 1'b0;
                end
                if ((!aw_valid[p] || aw_ready[p]) && aq[p].size() > 0) begin
                    if (gap[p] == 0 && (int'(aq[p][0].dly) >= 0 || seen_b >= -int'(aq[p][0].dly))) begin
                        ac[p] = aq[p].pop_front();
                        aw_valid[p] <= 1'b1;
                        {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]} <= {ac[p].id, ac[p].addr, ac[p].len, ac[p].user};
                        gap[p] = aq[p].size() > 0 && int'(aq[p][0].dly) > 0 ? int'(aq[p][0].dly) : 0;
                    end
                end
                // W: the beats of a burst, not before its command was accepted
                if (w_valid[p] && w_ready[p]) begin
                    $fwrite(fd, "W %0d %0d %0d\n", now, p, wq[p][0].num);
                    w_valid[p] <= 1'b0;
                    beat[p]++;
                    if (w_last[p]) begin
                        void'(wq[p].pop_front());
                        beat[p] = 0;
                        nw++;
                    end
                end
                if ((!w_valid[p] || w_ready[p]) && wq[p].size() > 0)
                    if (flush || (now >= wq[p][0].t + 48'(wq[p][0].hold) && int'($urandom_range(999)) >= int'(cfg_wstall_pm))) begin
                        w_valid[p] <= 1'b1;
                        w_real[p]  <= pattern(wq[p][0].num, beat[p]);
                        w_last[p]  <= beat[p] == int'(wq[p][0].len);
                    end
            end
            n_aw <= n_aw + na;
            n_b  <= n_b + nb;
            n_wl <= n_wl + nw;
        end
    assign w_data = flush ? {64{32'hDEAD_BEEF}} : w_real;   // hbf_route makes beats up only while flushing = 1
    always_comb begin
        done = n_aw == n_b && aw_valid == '0 && !go;
        for (int p = 0; p < 4; p++) if (aq[p].size() > 0 || wq[p].size() > 0) done = 1'b0;
    end
    assign quiet = done && wr_idle && blk_idle && rd_idle && lend_idle && cmd_idle && &np_idle;

    // ------------------------------------------------------------ log of everything else
    logic [NP-1:0]      busy_q, idle_q, lat_q;
    logic               sev_q, stop_q, flush_q;
    logic [7:0]         mu_q;
    logic [31:0]        tc_q;
    always @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            mu_q     <= '0;
            tc_q     <= '0;
            now      <= '0;
            busy_q   <= '0;
            idle_q   <= '0;
            lat_q    <= '0;
            {sev_q, stop_q, flush_q} <= '0;
            we_ready <= 1'b0;
        end else begin
            now     <= now + 1'b1;
            busy_q  <= wr_busy;
            idle_q  <= np_idle_o;
            lat_q   <= rd_lat;
            {sev_q, stop_q, flush_q} <= {cfg_severe, stop, flush};
            {mu_q, tc_q} <= {cfg_max_units, cfg_t_collect};
            if (now == 0 || {mu_q, tc_q} != {cfg_max_units, cfg_t_collect}) $fwrite(fd, "D %0d %0d %0d\n", now, cfg_max_units, cfg_t_collect);
            if ({sev_q, stop_q, flush_q} != {cfg_severe, stop, flush}) $fwrite(fd, "C %0d %0d %0d %0d\n", now, cfg_severe, stop, flush);
            if (inv_valid) $fwrite(fd, "I %0d %0d %0d\n", now, inv_page, inv_block);
            for (int p = 0; p < NP; p++) begin
                if (wr_busy[p] && !busy_q[p]) $fwrite(fd, "U %0d %0d\n", now, p);
                if (!wr_busy[p] && busy_q[p]) $fwrite(fd, "V %0d %0d\n", now, p);
                if (np_idle_o[p] && !idle_q[p] && wr_busy[p]) $fwrite(fd, "E %0d %0d %0d\n", now, p, l_np_fail[p]);
                if (!rd_lat[p] && lat_q[p] && wr_busy[p]) $fwrite(fd, "G %0d %0d\n", now, p);
            end
            for (int c = 0; c < 2; c++) if (wc_valid[c] && wc_ready[c]) $fwrite(fd, "P %0d %0d %0d %0d\n", now, wc_plane[c], wc_op[c], wc_row[c]);
            we_ready <= int'($urandom_range(999)) >= int'(cfg_westall_pm);
            if (we_valid && we_ready) $fwrite(fd, "H %0d %0d %0d %0d %0d %0d\n", now, we_event.kind, we_event.code, we_event.info, we_event.phys, we_event.page);
            if (ib_valid && ib_ready) $fwrite(fd, "y %0d %0d\n", now, ib_block);
            // the steps of hbf_wr_dir, in their order: S_ACT = 8
            if (`DIR.st == 4'd8 && `DIR.act) begin
                if (`DIR.op == 4'd0)
                    $fwrite(fd, "O %0d 0 %0d %0d %0d %0d %0d\n", now, `DIR.cu, `DIR.k, `DIR.ref_v, `DIR.ref_c, `DIR.hit);
                else if (`DIR.op == 4'd8) begin
                    if (`DIR.pl_set) $fwrite(fd, "O %0d 8 %0d %0d 0 0 0\n", now, `DIR.u, `DIR.k);
                end else
                    $fwrite(fd, "O %0d %0d %0d %0d %0d %0d %0d\n", now, `DIR.op, `DIR.u, `DIR.k, `DIR.k_u, `DIR.kc_u,
                            {`DIR.a_next, `DIR.a_info, `DIR.a_status});
            end
        end
    // rules of the interfaces
    /* verilator lint_off SYNCASYNCNET */
    for (genvar p = 0; p < 4; p++) begin : rules
        a_b: assert property (@(posedge clk) disable iff (!rst_i) b_valid[p] && !b_ready[p] |=> b_valid[p] && $stable({b_id[p], b_resp[p], b_user[p]}));
    end
    a_wb: assert property (@(posedge clk) disable iff (!rst_i) wb_valid && !wb_ready |=> wb_valid && $stable({wb_op, wb_block, wb_page}));
    a_we: assert property (@(posedge clk) disable iff (!rst_i) we_valid && !we_ready |=> we_valid && $stable(we_event));
    a_lend: assert property (@(posedge clk) disable iff (!rst_i) lp_req && lp_gnt |-> wr_busy[lp_plane] && !rd_lat[lp_plane])
        else $error("plane %0d is lent and not free", lp_plane);
    a_wq: assert property (@(posedge clk) disable iff (!rst_i) wr_idle |-> n_aw == n_b);
    for (genvar c = 0; c < 2; c++) begin : cmds
        a_wc:  assert property (@(posedge clk) disable iff (!rst_i) wc_valid[c] && !wc_ready[c] |=> wc_valid[c] && $stable({wc_op[c], wc_plane[c], wc_row[c]}));
        a_own: assert property (@(posedge clk) disable iff (!rst_i) wc_valid[c] |-> wr_busy[wc_plane[c]] && !rd_lat[wc_plane[c]]);
        a_ld:  assert property (@(posedge clk) disable iff (!rst_i) wi_valid[c] |-> wr_busy[wi_plane[c]] && !rd_lat[wi_plane[c]] && np_idle_o[wi_plane[c]]);
    end

    /* verilator lint_on SYNCASYNCNET */

    // ------------------------------------------------------------ what is in the array at the end: one pair of words per cycle
    int                 d_b, d_p, d_i;
    bit                 d_on;
    logic               d1;
    int                 d1_b, d1_p, d1_i;
    always @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            d_on    = 0;
            d1     <= 1'b0;
            dumped <= 1'b0;
            bk_v   <= 1'b0;
        end else begin
            bk_v <= bk_valid;
            bk_o <= bk_op;
            bk_p <= bk_page;
            d1   <= 1'b0;
            if (dump_go) begin
                d_on    = 1;
                d_b     = 0;
                d_p     = 0;
                d_i     = 0;
                dumped <= 1'b0;
            end
            if (d_on) begin
                while (d_b < NB && d_p >= u_blk.next[d_b]) begin
                    if (d_p == u_blk.next[d_b]) $fwrite(fd, "M %0d %0d %0d %0d %0d\n", d_b, u_blk.next[d_b], u_blk.phys[d_b], u_blk.failed[d_b], u_blk.retired[d_b]);
                    d_b++;
                    d_p = 0;
                end
                if (d_b == NB) begin
                    d_on    = 0;
                end else begin
                    bk_v <= 1'b1;
                    bk_o <= 3'd0;
                    bk_p <= {PB_W'(u_blk.phys[d_b]), BLK_LG'(d_p), PL_LG'(d_b % NP)};
                    bk_b <= 5'(d_i);
                    d1   <= 1'b1;
                    d1_b <= d_b;
                    d1_p <= d_p;
                    d1_i <= d_i;
                    if (d_i == 31) begin
                        d_i = 0;
                        d_p++;
                    end else d_i++;
                end
            end else if (!d1 && !d2 && !dump_go) dumped <= 1'b1;
        end
    logic               d2;
    int                 d2_b, d2_p, d2_i;
    always @(posedge clk) begin
        d2   <= d1 && rst_i;
        d2_b <= d1_b;
        d2_p <= d1_p;
        d2_i <= d1_i;
        if (d2) $fwrite(fd, "Z %0d %0d %0d %0h\n", d2_b, d2_p, d2_i, bk_q);
    end
endmodule
`default_nettype wire
