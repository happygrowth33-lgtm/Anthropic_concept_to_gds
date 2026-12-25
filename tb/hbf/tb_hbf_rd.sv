// Read path of an HBF channel with the core dies behind it, for functional tests.
//
// Four players put commands from files on the AR channels as fast as the device takes
// them; everything that is accepted, delivered or sensed goes into log files that the
// Python side checks against its own model. Python also has a hand on the hooks and on a
// second user of the core dies (wa_*, ni_*), who stands for the write path.
`default_nettype none
module tb_hbf_rd
    import hbf_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LST_LG = PL_LG - 1,
    parameter int TDL    = 8,
    parameter bit SCR    = 0                    // data in the array are scrambled
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cfg_retry_host,
    input  wire  [2:0]          cfg_max_lvl, cfg_cecc_thr,
    input  wire  [15:0]         cfg_batch_wait, cfg_thr_gap,
    input  wire                 thr_severe,
    // the core dies
    input  wire  [15:0]         cfg_tr, cfg_tr_blk, cfg_tr_wl,
    input  wire  [31:0]         cfg_tprog, cfg_ters, cfg_rber,
    input  wire  [9:0]          cfg_shift_pm, cfg_pfail_pm, cfg_nstall_pm,
    input  wire  [2:0]          cfg_shift_max,
    input  wire  [23:0]         cfg_bad_page,
    // the bench
    input  wire  [9:0]          cfg_rstall_pm,      // cycles per 1000 with RREADY low
    input  wire  [3:0]          cfg_rhold,          // RREADY of a port stays low
    input  wire  [9:0]          cfg_retired_pm, cfg_over_pm, cfg_pend_pm,   // hooks answer yes for a share of blocks, pages
    input  wire  [9:0]          cfg_blank_pm,
    input  wire  [9:0]          cfg_there_pm,       // pieces of an unfinished write that have arrived
    input  wire  [15:0]         cfg_pend_end,       // such a write ends at a time below this; 0: never
    input  wire                 cfg_dead,           // a page that is lost retires its block
    input  wire                 go,                 // play the command files
    input  wire                 flush,
    output logic                done,               // files played, everything answered
    output logic                idle,
    output logic [31:0]         n_ar, n_rl,         // commands accepted, commands completed
    output logic [47:0]         now,
    // hooks for Python
    input  wire                 inv_valid,
    input  wire  [22:0]         inv_page,
    input  wire                 inv_block,
    input  wire  [(1<<PL_LG)-1:0] wr_busy,
    output logic [(1<<PL_LG)-1:0] rd_pend, rd_lat, np_data, np_idle, np_fail,
    input  wire                 wa_valid,
    output logic                wa_ready,
    input  wire  [2:0]          wa_op,
    input  wire  [PL_LG-1:0]    wa_plane,
    input  wire  [22-PL_LG:0]   wa_row,
    input  wire                 ni_valid,
    input  wire  [4:0]          ni_beat,
    input  wire  [1151:0]       ni_data
);
    // Registers start with random contents, so nothing counts before the first reset.
    logic began, rst_i;
    initial began = 1'b0;
    always @(posedge clk or negedge rst_n) if (!rst_n) began <= 1'b1;
    assign rst_i = rst_n && began;

    logic [3:0]                 ar_valid, ar_ready, r_valid, r_ready, r_last;
    logic [3:0][13:0]           ar_id, r_id;
    logic [3:0][35:0]           ar_addr;
    logic [3:0][7:0]            ar_len;
    logic [3:0][8:0]            ar_user, r_user;
    logic [3:0][511:0]          r_data;
    logic [3:0][2:0]            r_resp;
    logic                       lk_valid, lk_retired, lk_over, lk_blank, ev_sense, pw_hit, pw_part;
    logic                       fw_valid, fw_ready;
    logic [PL_LG:0]             pw_tag, fw_tag;
    logic [4:0]                 fw_pair;
    logic [1:0]                 fw_there;
    logic [1:0][511:0]          fw_data;
    logic [22-BLK_LG:0]         lk_block, ev_block;
    logic [22:0]                pw_page;
    logic [1:0]                 ue_valid, ue_retire;
    logic [1:0][22:0]           ue_page;
    logic [1:0][22-BLK_LG:0]    ue_block;
    for (genvar c = 0; c < 2; c++) begin : ue
        assign ue_block[c] = {ue_page[c][22:PL_LG+BLK_LG], ue_page[c][PL_LG-1:0]};
    end
    logic [1:0]                 pe_valid, pe_uecc, pe_erased;
    logic [1:0][22:0]           pe_page;
    logic [1:0][2:0]            pe_lvl, pe_ncorr;
    logic [1:0]                 rc_valid, nc_valid, nc_ready, nd_valid, nd_free, nq_valid, niv;
    logic [1:0][2:0]            rc_op, nc_op, rc_lvl, nc_lvl;
    logic [1:0][PL_LG-1:0]      rc_plane, nc_plane, nd_plane;
    logic [1:0][22-PL_LG:0]     rc_row, nc_row;
    logic [1:0][4:0]            nd_beat;
    logic [1:0][1151:0]         nq_data;

    hbf_rd_core #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LST_LG(LST_LG), .SCR(SCR)) u_core (
        .clk, .rst_n(rst_i), .cfg_retry_host, .cfg_max_lvl, .cfg_cecc_thr, .cfg_batch_wait, .cfg_thr_gap, .thr_severe, .idle,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user,
        .r_valid, .r_ready, .r_id, .r_data, .r_resp, .r_last, .r_user,
        .lk_valid, .lk_block, .lk_retired, .lk_over, .lk_blank, .ev_sense, .ev_block, .ue_valid, .ue_page, .ue_retire,
        .pe_valid, .pe_page, .pe_lvl, .pe_ncorr, .pe_uecc, .pe_erased,
        .pw_page, .pw_tag, .pw_hit, .pw_part, .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data,
        .inv_valid, .inv_page, .inv_block, .wr_busy, .rd_pend, .rd_lat,
        .nc_valid(rc_valid), .nc_ready(nc_ready & ~wa_on), .nc_op(rc_op), .nc_plane(rc_plane), .nc_row(rc_row), .nc_lvl(rc_lvl),
        .np_data, .np_idle, .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data);

    nand_model #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(TDL)) u_nand (
        .clk, .rst_n(rst_i), .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_tprog, .cfg_ters, .cfg_rber, .cfg_shift_pm, .cfg_shift_max,
        .cfg_bad_page, .cfg_pfail_pm, .cfg_stall_pm(cfg_nstall_pm), .cfg_use_mem(1'b0), .cfg_alias(1'b1), .cfg_max_lvl,
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data,
        .ni_valid(niv), .ni_plane({2{wa_plane}}), .ni_beat({2{ni_beat}}), .ni_data({2{ni_data}}),
        .senses(), .opens(), .sense_ns());

    // ------------------------------------------------------------ the second user of the core dies
    // Reads go first, but a command that waits is not taken back.
    logic [1:0] wa_on, wa_lock;
    for (genvar c = 0; c < 2; c++) begin : mux
        assign wa_on[c]    = wa_lock[c] || (wa_valid && wa_plane[0] == 1'(c) && !rc_valid[c]);
        assign nc_valid[c] = wa_on[c] || rc_valid[c];
        assign nc_op[c]    = wa_on[c] ? wa_op    : rc_op[c];
        assign nc_plane[c] = wa_on[c] ? wa_plane : rc_plane[c];
        assign nc_row[c]   = wa_on[c] ? wa_row   : rc_row[c];
        assign nc_lvl[c]   = wa_on[c] ? 3'd0     : rc_lvl[c];
        assign niv[c]      = ni_valid && wa_plane[0] == 1'(c);
        always_ff @(posedge clk or negedge rst_i)
            if (!rst_i) wa_lock[c] <= 1'b0;
            else        wa_lock[c] <= wa_on[c] && !nc_ready[c];
    end
    assign wa_ready = |(wa_on & nc_ready);

    // ------------------------------------------------------------ hooks: a share of all blocks and pages
    function automatic int unsigned hash(input int unsigned x, input int unsigned salt);
        hash = x * 32'h9E37_79B1 ^ (salt * 32'h85EB_CA77);
        hash ^= hash >> 15; hash *= 32'h2C1B_3C6D; hash ^= hash >> 12;
    endfunction
    bit dead [int];                                 // blocks given up in this run
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            dead.delete();
            lk_retired <= 1'b0;
            lk_over    <= 1'b0;
            lk_blank   <= 1'b0;
            pw_part    <= 1'b0;
            pw_hit     <= 1'b0;
            ue_retire  <= '0;
        end else begin
            for (int c = 0; c < 2; c++) if (ue_valid[c] && cfg_dead) dead[int'(ue_block[c])] = 1;
            lk_retired <= hash(32'(lk_block), 7) % 1000 < 32'(cfg_retired_pm) || dead.exists(int'(lk_block));
            lk_over    <= hash(32'(lk_block), 8) % 1000 < 32'(cfg_over_pm);
            lk_blank   <= hash(32'(lk_block), 10) % 1000 < 32'(cfg_blank_pm);
            pw_hit     <= unfinished(pw_page);
            pw_part    <= unfinished(pw_page) && any_there(pw_page);
            ue_retire  <= {2{cfg_dead}};
        end

    // ------------------------------------------------------------ unfinished writes: a share of all pages
    // A piece that has arrived holds the inverted pattern of its place, so it cannot be taken for the array.
    // Page after page goes into the read buffers, in the order of the questions, with pauses.
    function automatic logic unfinished(input logic [22:0] page);
        return hash(32'(page), 9) % 1000 < 32'(cfg_pend_pm) && (cfg_pend_end == '0 || now < 48'(hash(32'(page), 11) % 32'(cfg_pend_end)));
    endfunction
    function automatic logic there(input logic [22:0] page, input logic [5:0] beat);
        return hash({3'd0, page, beat}, 12) % 1000 < 32'(cfg_there_pm);
    endfunction
    function automatic logic any_there(input logic [22:0] page);
        any_there = 1'b0;
        for (int i = 0; i < 64; i++) any_there |= there(page, 6'(i));
    endfunction
    typedef struct packed {
        logic [PL_LG:0] tag;
        logic [22:0]    page;
    } job_t;
    job_t       job [$];
    logic [4:0] at;
    int         fw_wait;
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            fw_valid <= 1'b0;
            fw_wait  = 0;
            at       = '0;
            job.delete();
        end else begin
            if (fw_valid && fw_ready) begin
                fw_valid <= 1'b0;
                {fw_tag, fw_pair, fw_there, fw_data} <= {(PL_LG+1)'($urandom), 5'($urandom), 2'b11, {32{32'hDEAD_BEEF}}};
            end
            if (fw_wait > 0) fw_wait--;
            else if ((!fw_valid || fw_ready) && job.size() > 0) begin
                fw_valid <= 1'b1;
                fw_tag   <= job[0].tag;
                fw_pair  <= at;
                for (int i = 0; i < 2; i++) begin
                    fw_there[i] <= there(job[0].page, {at, 1'(i)});
                    for (int j = 0; j < 16; j++) fw_data[i][32*j +: 32] <= ~({3'd0, job[0].page, at, 1'(i)} ^ (32'(j) * 32'h9E37_79B9));
                end
                at = at + 1'b1;
                if (at == '0) void'(job.pop_front());
                fw_wait = $urandom_range(7) == 0 ? $urandom_range(20) : 0;
            end
            if (lk_valid && unfinished(pw_page) && any_there(pw_page)) job.push_back('{tag: pw_tag, page: pw_page});
        end

    // ------------------------------------------------------------ what a writer relies on
    // rd_lat is high as long as reads use the array or a latch of a plane, rd_pend whenever they
    // want something from it. A plane that has been handed over gets no command from the reads.
    logic [(1<<PL_LG)-1:0] given;
    logic [3:0][(1<<PL_LG)-1:0] wrb_q;
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            given <= '0;
            wrb_q <= '0;
        end else begin
            wrb_q <= {wrb_q[2:0], wr_busy};
            given <= wr_busy & (given | (wrb_q[2] & wrb_q[1] & wrb_q[0] & ~rd_lat));
        end
    /* verilator lint_off SYNCASYNCNET */
    a_pend: assert property (@(posedge clk) disable iff (!rst_i) (rd_lat & ~rd_pend) == '0)
        else $error("rd_lat without rd_pend");
    for (genvar c = 0; c < 2; c++) begin : hand
        a_sense: assert property (@(posedge clk) disable iff (!rst_i) rc_valid[c] |-> rd_lat[rc_plane[c]] && !given[rc_plane[c]])
            else $error("sense on a plane that reads have given away");
        a_latch: assert property (@(posedge clk) disable iff (!rst_i) nd_valid[c] |-> rd_lat[nd_plane[c]] && !given[nd_plane[c]])
            else $error("latch of a plane used that reads have given away");
    end
    /* verilator lint_on SYNCASYNCNET */

    // ------------------------------------------------------------ players and logs
    int          rdlog;
    string       dir, rfn;
    initial begin
        if (!$value$plusargs("dir=%s", dir)) dir = ".";
        rdlog = $fopen({dir, "/rd.log"}, "w");
    end
    logic [3:0] act;
    logic       flush_q;
    int         quiet_n;
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            now <= '0; n_ar <= '0; n_rl <= '0; done <= 1'b1; quiet_n <= 0;
        end else begin
            now     <= now + 1'b1;
            n_ar    <= n_ar + 32'($countones(ar_valid & ar_ready));
            n_rl    <= n_rl + 32'($countones(r_valid & r_ready & r_last));
            quiet_n <= go || act != '0 || !idle ? 0 : quiet_n + 1;
            done    <= !go && quiet_n > 4;
            for (int c = 0; c < 2; c++) begin
                if (nc_valid[c] && nc_ready[c]) $fwrite(rdlog, "N %0d %0d %0d %0d %0d\n", now, c, nc_op[c], {nc_row[c], nc_plane[c]}, nc_lvl[c]);
                if (pe_valid[c]) $fwrite(rdlog, "P %0d %0d %0d %0d %0d %0d\n", now, pe_page[c], pe_lvl[c], pe_ncorr[c], pe_uecc[c], pe_erased[c]);
                if (ue_valid[c]) $fwrite(rdlog, "U %0d %0d\n", now, ue_block[c]);
            end
            if (ev_sense) $fwrite(rdlog, "C %0d %0d\n", now, ev_block);
            if (lk_valid) $fwrite(rdlog, "L %0d %0d %0d\n", now, lk_block, pw_page);
            if (u_core.cd[0].u_fill.hole || u_core.cd[1].u_fill.hole) $fwrite(rdlog, "G %0d\n", now);
        end
    always_ff @(posedge clk) begin                  // also in reset
        flush_q <= flush;
        if (flush && !flush_q) $fflush(rdlog);
    end
    /* verilator lint_off SYNCASYNCNET */
    a_idle: assert property (@(posedge clk) disable iff (!rst_i) idle |-> n_ar == n_rl) else $error("idle with a command inside");
    /* verilator lint_on SYNCASYNCNET */

    for (genvar p = 0; p < 4; p++) begin : port
        int           fd, n, gap, dly;
        logic [13:0]  id;
        logic [35:0]  addr;
        logic [7:0]   len;
        logic [8:0]   user;
        logic         have;
        always_ff @(posedge clk or negedge rst_i)
            if (!rst_i) begin
                fd = 0; have = 0; gap = 0; act[p] <= 1'b0; ar_valid[p] <= 1'b0;
            end else begin
                if (ar_valid[p] && ar_ready[p]) begin
                    $fwrite(rdlog, "A %0d %0d %0d %0h %0d %0d\n", now, p, ar_id[p], ar_addr[p], ar_len[p], ar_user[p]);
                    ar_valid[p] <= 1'b0;
                    have = 0;
                end
                if (go) fd = $fopen($sformatf("%s/cmd%0d.txt", dir, p), "r");
                if (gap > 0) gap--;
                if (fd != 0 && !have) begin
                    n = $fscanf(fd, "%d %d %h %d %d", dly, id, addr, len, user);
                    if (n == 5) begin
                        have = 1;
                        gap  = dly;
                    end else begin
                        $fclose(fd);
                        fd = 0;
                    end
                end
                if (have && gap == 0) begin
                    ar_valid[p] <= 1'b1;
                    ar_id[p]    <= id;
                    ar_addr[p]  <= addr;
                    ar_len[p]   <= len;
                    ar_user[p]  <= user;
                end
                act[p] <= fd != 0 || have;
            end
        always_ff @(posedge clk or negedge rst_i)
            if (!rst_i) r_ready[p] <= 1'b0;
            else begin
                r_ready[p] <= $urandom_range(999) >= 32'(cfg_rstall_pm) && !cfg_rhold[p];
                if (r_valid[p] && r_ready[p])
                    $fwrite(rdlog, "R %0d %0d %0d %0d %0d %0d %h\n", now, p, r_id[p], r_last[p], r_resp[p], r_user[p], r_data[p]);
            end
        // what is offered stays until it is taken
        /* verilator lint_off SYNCASYNCNET */
        a_r: assert property (@(posedge clk) disable iff (!rst_i)
            r_valid[p] && !r_ready[p] |=> r_valid[p] && $stable({r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]}));
        a_user: assert property (@(posedge clk) disable iff (!rst_i) r_valid[p] |-> r_user[p][1:0] == 2'b00);
        /* verilator lint_on SYNCASYNCNET */
    end
endmodule
`default_nettype wire
