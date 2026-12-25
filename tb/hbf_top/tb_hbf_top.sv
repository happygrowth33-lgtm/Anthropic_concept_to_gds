// One complete channel of the base die with the core dies behind it.
//
// The host is four players that put commands from files on the AXI ports as fast as they are taken. What is accepted
// and answered goes into a log, which Python compares with its own model of the memory (ref_top.py). Python has the
// other hands: the power switch, the reset, registers over the sideband, the temperature, the loss of the link and
// the back door of the core dies.
//
// Files (in +dir=):  rd<p>.txt  "pause id addr len user"     commands of port p, pause in cycles
//                    wr<p>.txt  "pause id addr len user page n"   for the write address channel; n commands belong to
//                               this page (a number of the bench, -1: none)
//                    wd<p>.txt  "pause last data"            one line per beat
// Log top.log:       A now port id addr len user             read command taken
//                    R now port id last resp user data       beat delivered
//                    W now port id addr len user             write command taken
//                    D now port last                         beat of write data taken
//                    B now port id resp user                 answer to a write
//                    X now what                              0 reset on, 1 reset off, 2 link lost, 3 link back, 4 no power
`default_nettype none
/* verilator lint_off SYNCASYNCNET */
module tb_hbf_top
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 4,
    parameter int LB_W   = 2,
    parameter int SPARES = 2,
    parameter int STAGES = 4,
    parameter int TDL    = 8
) (
    input  wire                 clk,
    input  wire                 pwr_n,          // supply of base die and core dies
    input  wire                 rst_n,          // reset of the channel alone
    // core dies
    input  wire  [15:0]         cfg_tr, cfg_tr_blk, cfg_tr_wl,
    input  wire  [31:0]         cfg_tprog, cfg_ters, cfg_rber, cfg_trst_up, cfg_trst,
    input  wire  [9:0]          cfg_shift_pm, cfg_pfail_pm, cfg_nstall_pm, cfg_fbad_pm,
    input  wire  [2:0]          cfg_shift_max,
    input  wire                 cfg_new,        // as delivered: everything erased
    input  wire  [(1<<PL_LG)-1:0] cfg_mute,     // planes that never answer: neither idle nor data
    input  wire  [1:0]          cfg_deaf,       // channels of the core dies that never get ready
    input  wire                 bk_valid,
    input  wire  [2:0]          bk_op,
    input  wire  [31:0]         bk_page,        // {physical block, page of the block, plane}
    input  wire  [4:0]          bk_beat,
    input  wire  [1151:0]       bk_data,
    output logic [1151:0]       bk_q,
    output logic [15:0]         bk_next,
    output logic [31:0]         senses, opens,
    // host
    input  wire                 go_r, go_w,     // rising edge: play the files
    input  wire  [9:0]          cfg_r_cmds,     // the host has at most so many reads per port under way, the link has no more; 0: no limit
    input  wire                 cfg_w_free,     // write data may come before their command
    input  wire  [7:0]          cfg_w_units,    // the host has at most so many pages begun and not answered; 0: no limit
    input  wire  [9:0]          cfg_w_cmds,     // and so many commands per port; 0: no limit
    input  wire  [7:0]          cfg_w_turn,     // cycles from the last answer to a page until the host sends another one for it
    input  wire  [9:0]          cfg_rstall_pm, cfg_bstall_pm,   // cycles per 1000 in which an answer is not taken
    input  wire  [3:0]          cfg_rhold,      // no read data are taken at this port
    input  wire  [9:0]          cfg_rate,       // bytes per cycle that the link brings to the host, all ports together; 0: no limit
    output logic                busy_r, busy_w, // files not finished, or answers missing
    output logic [31:0]         n_ar, n_rl, n_aw, n_b,
    output logic [47:0]         now,
    input  wire                 log_flush,
    // registers through the sideband: one access per rising edge of sb_go
    input  wire                 sb_go, sb_we, sb_mmio,
    input  wire  [19:0]         sb_addr,
    input  wire  [31:0]         sb_wdata,
    output logic                sb_done,
    output logic [31:0]         sb_q,
    output logic                sb_bad,
    // the rest of the die
    input  wire  [7:0]          tj,
    input  wire                 flush,
    output logic                flushing,
    input  wire                 lk_event_valid,
    input  wire  [3:0]          lk_event_code,
    input  wire  [7:0][31:0]    lk_stat,
    output logic                run, fatal, irq, light, cattrip, shutdown, tables_ok, cold, rst_req,
    output logic [1:0]          shst, rst_type,
    output logic [6:0]          idles           // of route, reads, writes, tables, commands; quiet, own
);
    // Registers start with random contents, so nothing counts before the first loss of power has ended.
    logic began, pwr_i, rst_i, rst_q, pwr_q, link_i, link_q;
    initial began = 1'b0;
    int n_on;
    initial begin n_on = 0; $assertoff; end
    always @(posedge clk) if (n_on < 8) begin n_on <= n_on + 1; if (n_on == 7) $asserton; end
    always @(posedge clk or negedge pwr_n) if (!pwr_n) began <= 1'b1;
    assign pwr_i  = pwr_n || !began;
    assign rst_i  = rst_n && pwr_i;
    assign link_i = !flush && !flushing;
    always_comb hbf_top_env::dark = !pwr_i;

    // ------------------------------------------------------------ the channel
    logic [3:0]                 ar_valid, ar_ready, r_valid, r_ready, r_last;
    logic [3:0]                 aw_valid, aw_ready, w_valid, w_ready, w_last, b_valid, b_ready;
    logic [3:0][ID_W-1:0]       ar_id, r_id, aw_id, b_id;
    logic [3:0][ADDR_W-1:0]     ar_addr, aw_addr;
    logic [3:0][7:0]            ar_len, aw_len;
    logic [3:0][USER_W-1:0]     ar_user, r_user, aw_user, b_user;
    logic [3:0][511:0]          r_data, w_data;
    logic [3:0][2:0]            r_resp, b_resp;
    logic                       ao_valid, ao_ack, ao_we, sb_valid, sb_ack, sb_err, first;
    logic [11:0]                ao_addr;
    logic [31:0]                ao_wdata, ao_rdata, sb_rdata;
    logic [1:0]                 nc_valid, nc_ready, nr_ready, nd_valid, nd_free, nq_valid, ni_valid;
    logic [1:0][2:0]            nc_op, nc_lvl;
    logic [1:0][PL_LG-1:0]      nc_plane, nd_plane, ni_plane;
    logic [1:0][PB_W+BLK_LG-1:0] nc_row;
    logic [1:0][4:0]            nd_beat, ni_beat;
    logic [1:0][2*CW_W-1:0]     nq_data, ni_data;
    logic [(1<<PL_LG)-1:0]      np_data, np_idle, np_fail, l_data, l_idle;
    logic [1:0]                 l_ready, pins_clk, pins_rst_n;
    assign np_data  = l_data & ~cfg_mute;
    assign np_idle  = l_idle & ~cfg_mute;
    assign nr_ready = l_ready & ~cfg_deaf;
    hbf_channel #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(STAGES)) dut (.*, .rst_n(rst_i));

    assign idles = {dut.fl_idle, dut.rd_idle, dut.wr_idle, dut.blk_idle, dut.dat_idle, dut.quiet, dut.own};
    a_cfg: assert property (@(posedge clk) disable iff (!rst_i)
            !$stable({dut.cfg_retry_host, dut.cfg_max_lvl, dut.cfg_cecc_thr, dut.cfg_batch_wait}) |-> $past(dut.fl_idle && dut.rd_idle))
        else $error("the settings of the reads changed while the read path was at work");

    // The core dies do not see a reset of the channel alone: a command that waits at their pins just then (h_*) is still taken.
    typedef struct packed {
        logic [2:0]             op, lvl;
        logic [PL_LG-1:0]       plane;
        logic [PB_W+BLK_LG-1:0] row;
    } nc_t;
    logic [1:0] h_valid;
    nc_t  [1:0] h_nc, c_nc, d_nc;
    for (genvar c = 0; c < 2; c++) begin : pin
        assign c_nc[c] = {nc_op[c], nc_lvl[c], nc_plane[c], nc_row[c]};
        assign d_nc[c] = h_valid[c] ? h_nc[c] : c_nc[c];
        always_ff @(posedge clk) if (!h_valid[c]) h_nc[c] <= c_nc[c];
        a_same: assert property (@(posedge clk) disable iff (!rst_i) nc_valid[c] && !nc_ready[c] |=> nc_valid[c] && $stable(c_nc[c]))
            else $error("command changed before the core dies took it");
        a_late: assert property (@(posedge clk) disable iff (!pwr_i) nc_valid[c] && h_valid[c] |-> c_nc[c] == h_nc[c])
            else $error("a new command while one from before the reset waits");
    end
    always_ff @(posedge clk or negedge pwr_i)
        if (!pwr_i) h_valid <= '0;
        else        h_valid <= (nc_valid | h_valid) & ~nc_ready;

    logic [47:0] sense_ns;
    nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(TDL), .NBLK((1 << LB_W) + SPARES + 1)) dies (
        .*, .rst_n(pwr_i), .cfg_bad_page('1), .cfg_stall_pm(cfg_nstall_pm), .cfg_use_mem(1'b0), .bk_page(bk_page[PB_W+BLK_LG+PL_LG-1:0]),
        .nc_valid(nc_valid | h_valid), .nc_op({d_nc[1].op, d_nc[0].op}), .nc_plane({d_nc[1].plane, d_nc[0].plane}),
        .nc_row({d_nc[1].row, d_nc[0].row}), .nc_lvl({d_nc[1].lvl, d_nc[0].lvl}),
        .np_data(l_data), .np_idle(l_idle), .nr_ready(l_ready));

    // ------------------------------------------------------------ always-on part of the die (hbf_aon)
    // The tables count as long as there was power since the channel has last had them ready. `first` is 1 from a loss of the
    // power until the channel has been out of its reset for 128 cycles: it falls while the channel lives, and no reset raises
    // it, for what it clears is cleared all through a reset, not only in the cycle behind it.
    logic        kept;
    logic [7:0]  ran;
    logic [31:0] ao_mem [1024];
    logic [3:0]  ao_t;
    always_ff @(posedge clk or negedge pwr_i)
        if (!pwr_i) begin
            kept <= 1'b0; cold <= 1'b1; ran <= '0; first <= 1'b1; ao_t <= '0; ao_ack <= 1'b0;
        end else begin
            if (!rst_i)         cold <= !kept;
            else if (tables_ok) kept <= 1'b1;
            if (!ran[7])        ran  <= rst_i ? ran + 8'd1 : '0;
            first  <= !ran[7];
            ao_t   <= ao_valid && !ao_ack ? ao_t + 4'd1 : '0;
            ao_ack <= ao_valid && !ao_ack && ao_t == 4'd9;
            if (ao_t == 4'd9 && ao_we) ao_mem[ao_addr[11:2]] <= ao_wdata;
            ao_rdata <= ao_mem[ao_addr[11:2]];
        end

    // ------------------------------------------------------------ registers from outside
    logic sb_go_q;
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            sb_valid <= 1'b0; sb_go_q <= 1'b0; sb_done <= 1'b0;
        end else begin
            sb_go_q <= sb_go;
            if (sb_go && !sb_go_q) begin
                sb_valid <= 1'b1;
                sb_done  <= 1'b0;
            end else if (sb_valid && sb_ack) begin
                sb_valid <= 1'b0;
                sb_done  <= 1'b1;
                sb_q     <= sb_rdata;
                sb_bad   <= sb_err;
            end
        end

    // ------------------------------------------------------------ log
    int    fd;
    string dir;
    logic  go_r_q, go_w_q, log_q;
    initial begin
        if (!$value$plusargs("dir=%s", dir)) dir = ".";
        fd  = $fopen({dir, "/top.log"}, "w");
        now = '0;
    end
    always @(posedge clk) begin                     // also without power
        now    <= now + 48'd1;
        rst_q  <= rst_i;
        pwr_q  <= pwr_i;
        link_q <= link_i;
        log_q  <= log_flush;
        go_r_q <= go_r;
        go_w_q <= go_w;
        if (rst_q  && !rst_i)           $fwrite(fd, "X %0d 0\n", now);
        if (!rst_q &&  rst_i)           $fwrite(fd, "X %0d 1\n", now);
        if (link_q && !link_i && rst_i) $fwrite(fd, "X %0d 2\n", now);
        if (!link_q && link_i && rst_i) $fwrite(fd, "X %0d 3\n", now);
        if (pwr_q  && !pwr_i)           $fwrite(fd, "X %0d 4\n", now);
        if (log_flush && !log_q) begin
            $fflush(fd);
            if (dies.logfile != 0) $fflush(dies.logfile);
        end
    end

    // ------------------------------------------------------------ host
    logic [3:0] act_r, act_w, end_r, end_b, new_r, new_w;

    // Pages that the host has begun: how many of the answers to a page are missing, and to which page does an answer
    // belong (the oldest command with its port and ID).
    int unsigned open_u;
    int          left_u [int], of_u [longint], head_u [int], tail_u [int], open_c [4];
    longint      over_u [$];                                // answered, but the host has not heard of it yet: until when
    int          ask_u [4], ask_n [4], now_u [4];           // page of the next command, how many it has; page of the one that is offered
    logic [3:0]  ask;
    int          who, uu;
    function automatic logic may(int p, int u);             // the command may go out
        return (u < 0 || left_u.exists(u) != 0) && (cfg_w_cmds == '0 || open_c[p] < int'(cfg_w_cmds));
    endfunction
    always @(posedge clk or negedge rst_i)
        if (!rst_i || !link_i) begin
            open_u = 0;
            left_u.delete(); of_u.delete(); head_u.delete(); tail_u.delete(); over_u.delete();
            for (int p = 0; p < 4; p++) open_c[p] = 0;
        end else begin
            for (int p = 0; p < 4; p++) begin
                if (new_w[p]) begin
                    who = p << ID_W | int'(aw_id[p]);
                    if (tail_u.exists(who) == 0) begin
                        tail_u[who] = 0;
                        head_u[who] = 0;
                    end
                    of_u[longint'(who) << 32 | longint'(tail_u[who])] = now_u[p];
                    tail_u[who]++;
                    open_c[p]++;
                end
                if (end_b[p]) begin
                    who = p << ID_W | int'(b_id[p]);
                    if (head_u.exists(who) != 0) begin
                        uu = of_u[longint'(who) << 32 | longint'(head_u[who])];
                        of_u.delete(longint'(who) << 32 | longint'(head_u[who]));
                        head_u[who]++;
                        open_c[p]--;
                        if (uu >= 0) begin
                            left_u[uu]--;
                            if (left_u[uu] == 0) over_u.push_back(longint'(now) + longint'(cfg_w_turn));
                        end
                    end
                end
            end
            while (over_u.size() > 0 && over_u[0] <= longint'(now)) begin
                void'(over_u.pop_front());
                open_u--;
            end
            for (int p = 0; p < 4; p++)
                if (ask[p] && ask_u[p] >= 0 && left_u.exists(ask_u[p]) == 0 && (cfg_w_units == '0 || open_u < 32'(cfg_w_units))) begin
                    left_u[ask_u[p]] = ask_n[p];
                    open_u++;
                end
        end

    // the link: a token bucket as in tb/hbf/hbf_ch_real.sv, the ports with data in turn
    int         credit, left;
    logic [1:0] rot, rot_nx;
    logic [3:0] pass, r_ok;
    always_comb begin
        left   = credit + int'(cfg_rate) > 512 ? 512 : credit + int'(cfg_rate);
        pass   = '0;
        rot_nx = rot;
        for (int i = 0; i < 4; i++)
            if (r_valid[2'(rot + 2'(i))] && r_ok[2'(rot + 2'(i))] && (left >= 64 || cfg_rate == '0)) begin
                pass[2'(rot + 2'(i))] = 1'b1;
                left  -= 64;
                rot_nx = 2'(rot + 2'(i) + 2'd1);
            end
    end
    assign r_ready = pass;
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            credit <= 0;
            rot    <= '0;
        end else begin
            credit <= cfg_rate == '0 ? 0 : left;
            rot    <= rot_nx;
        end
    for (genvar p = 0; p < 4; p++) begin : port
        int                 fr, fa, fw, nr, nw, wait_r, wait_a, wait_w, ahead;       // ahead: commands taken minus bursts of data begun
        logic               have_r, have_a, have_w, head;       // head: the next beat of data is the first one of its burst
        logic [ID_W-1:0]    id_r, id_a;
        logic [ADDR_W-1:0]  adr_r, adr_a;
        logic [7:0]         len_r, len_a;
        logic [USER_W-1:0]  usr_r, usr_a;
        logic               lst;
        logic [511:0]       dat;
        int                 unit, cmds, open_r;             // open_r: reads whose last beat has not come
        assign new_r[p] = ar_valid[p] && ar_ready[p] && link_i;
        assign new_w[p] = aw_valid[p] && aw_ready[p] && link_i;
        assign end_r[p] = r_valid[p] && r_ready[p] && r_last[p] && link_i;
        assign end_b[p] = b_valid[p] && b_ready[p] && link_i;

        always_ff @(posedge clk or negedge rst_i)
            if (!rst_i) begin
                fr = 0; have_r = 0; wait_r = 0; open_r = 0; act_r[p] <= 1'b0; ar_valid[p] <= 1'b0;
            end else if (!link_i) begin             // the link is gone: the host forgets what it was doing
                fr = 0; have_r = 0; wait_r = 0; open_r = 0; act_r[p] <= 1'b0; ar_valid[p] <= 1'b0;
            end else begin
                open_r += int'(new_r[p]) - int'(end_r[p]);
                if (new_r[p]) begin
                    $fwrite(fd, "A %0d %0d %0d %0h %0d %0d\n", now, p, ar_id[p], ar_addr[p], ar_len[p], ar_user[p]);
                    ar_valid[p] <= 1'b0;
                    have_r = 0;
                end
                if (go_r && !go_r_q) fr = $fopen($sformatf("%s/rd%0d.txt", dir, p), "r");
                if (wait_r > 0) wait_r--;
                if (fr != 0 && !have_r) begin
                    nr = $fscanf(fr, "%d %d %h %d %d", wait_r, id_r, adr_r, len_r, usr_r);
                    if (nr == 5) have_r = 1;
                    else begin
                        $fclose(fr);
                        fr = 0; wait_r = 0;
                    end
                end
                if (have_r && wait_r == 0 && (cfg_r_cmds == '0 || open_r < int'(cfg_r_cmds))) begin
                    ar_valid[p] <= 1'b1;
                    {ar_id[p], ar_addr[p], ar_len[p], ar_user[p]} <= {id_r, adr_r, len_r, usr_r};
                end
                act_r[p] <= fr != 0 || have_r;
            end

        always_ff @(posedge clk or negedge rst_i)
            if (!rst_i) begin
                fa = 0; fw = 0; have_a = 0; have_w = 0; wait_a = 0; wait_w = 0; ahead = 0; head = 1;
                act_w[p] <= 1'b0; aw_valid[p] <= 1'b0; w_valid[p] <= 1'b0; ask[p] <= 1'b0;
            end else if (!link_i) begin
                fa = 0; fw = 0; have_a = 0; have_w = 0; wait_a = 0; wait_w = 0; ahead = 0; head = 1;
                act_w[p] <= 1'b0; aw_valid[p] <= 1'b0; w_valid[p] <= 1'b0; ask[p] <= 1'b0;
            end else begin
                if (new_w[p]) begin
                    $fwrite(fd, "W %0d %0d %0d %0h %0d %0d\n", now, p, aw_id[p], aw_addr[p], aw_len[p], aw_user[p]);
                    aw_valid[p] <= 1'b0;
                    have_a = 0;
                    ahead++;
                end
                if (w_valid[p] && w_ready[p]) begin
                    $fwrite(fd, "D %0d %0d %0d\n", now, p, w_last[p]);
                    w_valid[p] <= 1'b0;
                    have_w = 0;
                    head  = w_last[p];
                end
                if (go_w && !go_w_q) begin
                    fa = $fopen($sformatf("%s/wr%0d.txt", dir, p), "r");
                    fw = $fopen($sformatf("%s/wd%0d.txt", dir, p), "r");
                end
                if (wait_a > 0) wait_a--;
                if (wait_w > 0) wait_w--;
                if (fa != 0 && !have_a) begin
                    nw = $fscanf(fa, "%d %d %h %d %d %d %d", wait_a, id_a, adr_a, len_a, usr_a, unit, cmds);
                    if (nw == 7) have_a = 1;
                    else begin
                        $fclose(fa);
                        fa = 0; wait_a = 0;
                    end
                end
                if (fw != 0 && !have_w) begin
                    nw = $fscanf(fw, "%d %d %h", wait_w, lst, dat);
                    if (nw == 3) have_w = 1;
                    else begin
                        $fclose(fw);
                        fw = 0; wait_w = 0;
                    end
                end
                ask[p]   <= have_a && wait_a == 0;
                ask_u[p] <= unit;
                ask_n[p] <= cmds;
                if (have_a && wait_a == 0 && may(p, unit)) begin
                    aw_valid[p] <= 1'b1;
                    now_u[p]    <= unit;
                    {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]} <= {id_a, adr_a, len_a, usr_a};
                end
                if (have_w && wait_w == 0 && (!head || ahead > 0 || cfg_w_free) && !(w_valid[p] && !w_ready[p])) begin
                    if (head) ahead--;
                    head       = 0;
                    w_valid[p] <= 1'b1;
                    {w_last[p], w_data[p]} <= {lst, dat};
                end
                act_w[p] <= fa != 0 || fw != 0 || have_a || have_w;
            end

        always_ff @(posedge clk or negedge rst_i)
            if (!rst_i) begin
                r_ok[p]    <= 1'b0;
                b_ready[p] <= 1'b0;
            end else begin
                r_ok[p]    <= $urandom_range(999) >= 32'(cfg_rstall_pm) && !cfg_rhold[p] && link_i;
                b_ready[p] <= $urandom_range(999) >= 32'(cfg_bstall_pm) && link_i;
                if (r_valid[p] && r_ready[p] && link_i)
                    $fwrite(fd, "R %0d %0d %0d %0d %0d %0d %h\n", now, p, r_id[p], r_last[p], r_resp[p], r_user[p], r_data[p]);
                if (b_valid[p] && b_ready[p] && link_i)
                    $fwrite(fd, "B %0d %0d %0d %0d %0d\n", now, p, b_id[p], b_resp[p], b_user[p]);
            end

        // what is offered stays until it is taken, also what goes to the core dies
        a_r: assert property (@(posedge clk) disable iff (!rst_i || !link_i)
            r_valid[p] && !r_ready[p] |=> r_valid[p] && $stable({r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]}));
        a_b: assert property (@(posedge clk) disable iff (!rst_i || !link_i)
            b_valid[p] && !b_ready[p] |=> b_valid[p] && $stable({b_id[p], b_resp[p], b_user[p]}));
    end
    for (genvar c = 0; c < 2; c++) begin : die
        a_nc: assert property (@(posedge clk) disable iff (!rst_i)
            nc_valid[c] && !nc_ready[c] |=> nc_valid[c] && $stable({nc_op[c], nc_plane[c], nc_row[c], nc_lvl[c]}));
    end

    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i)       {n_ar, n_rl, n_aw, n_b} <= '0;
        else if (!link_i) {n_ar, n_rl, n_aw, n_b} <= '0;
        else begin
            n_ar <= n_ar + 32'($countones(new_r));
            n_rl <= n_rl + 32'($countones(end_r));
            n_aw <= n_aw + 32'($countones(new_w));
            n_b  <= n_b  + 32'($countones(end_b));
        end
    assign busy_r = go_r || act_r != '0 || n_ar != n_rl;
    assign busy_w = go_w || act_w != '0 || n_aw != n_b;
endmodule
`default_nettype wire
