// Bench of hbf_route + hbf_csr + hbf_log. Python (bench.py) hands over whole commands, one per clock, and reads what
// happened from a trace file; everything that needs a decision in every cycle is done in here:
//   host        four AXI ports, the sideband, all with random pauses
//   flash       stands in for read and write path: any order between IDs, the order of the commands within one
//   aon         always-on registers: 256 words of memory
//   blk         jobs, bitmap of retired blocks, table entries (from a hash that bench.py calculates, too)
//   events      five sources with ready, two channels of pages and the link without
// Flash data say themselves what they are: every 8 bytes hold {lane, port, beat, id, address}.
`default_nettype none
/* verilator lint_off PROCASSINIT */
/* verilator lint_off SYNCASYNCNET */
module tb_hbf_csr
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG   = 4,
    parameter int BLK_LG  = 4,
    parameter int LB_W    = 3,
    parameter int ZB_LG   = 1,
    parameter int RST_GAP = 64,
    parameter int TMO_LG  = 12,
    parameter int SEV_LG  = 6,
    parameter int WAIT_LG = 8,
    parameter int CNT_W   = 10,
    parameter int ASK_LG  = 20,
    parameter int OLD_LG  = 14,
    parameter int RUN_LG  = 26,
    parameter int US_NS   = 1000,               // nanoseconds that count as a microsecond
    parameter int S_US    = 20                  // microseconds that count as a second
) (
    input wire clk
);
    typedef struct packed {
        logic [ID_W-1:0]   id;
        logic [ADDR_W-1:0] addr;
        logic [7:0]        len;
        logic [USER_W-1:0] user;
    } cmd_t;
    localparam int NB_LG = LB_W + PL_LG;

    // ------------------------------------------------------------ set by Python
    logic               rst_n = 0, cold = 1, run = 0, fatal = 0, light = 0, severe = 0, shutdown = 0, ces = 0, flush = 0;
    logic               st_safe = 0;
    logic [1:0]         shst = 0;
    logic [2:0]         st_start = 0, st_spare_min = 4;
    logic [31:0]        st_copy = 0, st_avg = 0, st_units = 0, st_pages = 0, st_erases = 0, st_pec_sum = 0;
    logic [15:0]        st_retired = 0, st_bad = 0, st_pec_max = 0, st_share = '1;
    logic [7:0]         st_tj = 50;
    logic [7:0][31:0]   lk_stat = 0;
    // pauses, in 1/256: a new valid is held back, ready is 0
    logic [8:0]         p_ar = 0, p_aw = 0, p_w = 0, p_r = 0, p_b = 0, p_fa = 0, p_fr = 0, p_sb = 0, p_ev = 0;
    logic               w_late = 0;             // write data wait for their command
    logic [3:0]         r_stop = 0, b_stop = 0, f_hold = 0, h_stop = 0;    // a port takes no answer; flash answers nothing; no new command
    logic               lost = 0;               // the link is gone: the host is silent, its commands are forgotten
    int                 f_lat = 40;             // flash: largest delay of an answer
    int                 d_ao = 6, d_bq = 6, d_ad = 30, d_ask = 6;           // largest delays of the others
    int                 d_rest = 20;            // read path: busy after its last answer, at most
    logic [3:0]         n_way = 0;              // registers in the wires rd_hold, rd_none and rd_idle
    logic [2:0]         n_link = 0;             // in the serial link, each way; new values only in a reset
    logic               ao_dead = 0, bm_dead = 0, bq_dead = 0;
    logic               ad_hold = 0, er_hold = 0, sj_hold = 0;              // no job is taken; a Secure Erase, a short job does not end
    logic [3:0]         ad_bad_e = 0, ad_bad_s = 0;                         // status of the next jobs
    int                 ad_bad_at = 0;          // this short job (from 1) fails with ad_bad_s
    int                 pe_gap = 32, lk_gap = 40;               // cycles between two pages of a channel, two events of the link
    logic               pe_both = 0;                            // pages of the two channels only come together, in one cycle
    logic               tr_flush = 0, tr_flash = 0;
    // one command per clock
    logic               pu_go = 0;
    logic [3:0]         pu_kind = 0;            // 0 AR, 1 AW with data, 2 sideband, 3 event, 4 page read, 5 link event, 6 always-on word
    logic [1:0]         pu_port = 0;
    logic [578:0]       pu_data = 0;

    // ------------------------------------------------------------ the three parts and their memory
    logic [3:0]                 ar_valid, ar_ready, r_valid, r_ready, r_last, aw_valid, aw_ready, w_valid, w_ready, w_last, b_valid, b_ready;
    logic [3:0][ID_W-1:0]       ar_id, r_id, aw_id, b_id;
    logic [3:0][ADDR_W-1:0]     ar_addr, aw_addr;
    logic [3:0][7:0]            ar_len, aw_len;
    logic [3:0][USER_W-1:0]     ar_user, r_user, aw_user, b_user;
    logic [3:0][511:0]          r_data, w_data;
    logic [3:0][2:0]            r_resp, b_resp;
    logic [3:0]                 f_ar_valid, f_ar_ready, f_r_valid, f_r_ready, f_r_last, f_aw_valid, f_aw_ready, f_w_valid, f_w_ready, f_w_last,
                                f_b_valid, f_b_ready;
    logic [3:0][ID_W-1:0]       f_ar_id, f_r_id, f_aw_id, f_b_id;
    logic [3:0][ADDR_W-1:0]     f_ar_addr, f_aw_addr;
    logic [3:0][7:0]            f_ar_len, f_aw_len;
    logic [3:0][USER_W-1:0]     f_ar_user, f_r_user, f_aw_user, f_b_user;
    logic [3:0][511:0]          f_r_data, f_w_data;
    logic [3:0][2:0]            f_r_resp, f_b_resp;
    // serial link between hbf_route and hbf_csr, n_link registers in each direction. m_* are the wires at hbf_route
    logic                       m_dn_v, m_up_v, m_up_kind, cfg_ask, cfg_free;
    logic [1:0]                 m_dn_kind, m_dn_port, m_up_port;
    logic [31:0]                m_dn_d, m_up_d;
    logic [3:0]                 m_w_new, m_r_free, m_b_free, m_ar_free, m_aw_free, m_w_go;
    typedef struct packed {logic v; logic [1:0] kind, port; logic [31:0] d; logic [3:0] w_new, r_free, b_free; logic flushing, ad_wait, cfg_free;} dn_t;
    typedef struct packed {logic v, kind; logic [1:0] port; logic [31:0] d; logic [3:0] ar_free, aw_free, w_go; logic cfg_ask;} up_t;
    dn_t [7:0]                  l_dn;
    up_t [7:0]                  l_up;
    dn_t                        e_dn;           // at the other end
    up_t                        e_up;
    assign e_dn = l_dn[n_link];
    assign e_up = l_up[n_link];
    assign l_dn[0] = {m_dn_v, m_dn_kind, m_dn_port, m_dn_d, m_w_new, m_r_free, m_b_free, flushing, ad_wait, cfg_free};
    assign {m_up_v, m_up_kind, m_up_port, m_up_d, m_ar_free, m_aw_free, m_w_go, cfg_ask} = e_up;
    for (genvar i = 0; i < 7; i++) begin : g_link
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {l_dn[i+1], l_up[i+1]} <= '0;
            else        {l_dn[i+1], l_up[i+1]} <= {l_dn[i], l_up[i]};
    end
    logic                       rd_hold, rd_none, rd_idle, rd_hold_d, rt_none, rc_idle;
    logic [2:0][15:0]           way = '0;       // rd_hold on its way to hbf_route, rd_none and rd_idle to hbf_csr
    always @(posedge clk)
        for (int i = 0; i < 3; i++) way[i] <= rst_n ? {way[i][14:0], i == 0 ? rd_hold : i == 1 ? rt_none : rc_idle} : '0;
    assign rd_hold_d = n_way == '0 ? rd_hold : way[0][n_way-4'd1];
    assign rd_none   = n_way == '0 ? rt_none : way[1][n_way-4'd1];
    assign rd_idle   = n_way == '0 ? rc_idle : way[2][n_way-4'd1];
    logic                       flushing, f_flushing, fl_idle, ad_wait, en, stop_req, irq, lockout, rst_req, ces_clr;
    logic [1:0]                 rst_type;
    logic                       ao_valid, ao_ack, ao_we, sb_valid, sb_ack, sb_we, sb_mmio, sb_err;
    logic [11:0]                ao_addr;
    logic [31:0]                ao_wdata, ao_rdata, sb_wdata, sb_rdata;
    logic [19:0]                sb_addr;
    logic                       cfg_retry_host, cfg_keep;
    logic [2:0]                 cfg_max_lvl, cfg_cecc_thr;
    logic [15:0]                cfg_batch_wait, cfg_gap_min, cfg_gap_max;
    logic [7:0]                 cfg_max_units, cfg_max_erase, cfg_shut, cfg_step, cfg_prop, cfg_max_prog;
    logic [31:0]                cfg_t_collect;
    logic [1:0]                 cfg_wls, cfg_lost_limit;
    logic [RDC_W-1:0]           cfg_rd_limit;
    logic [23:0]                cfg_tttemp, cfg_period;
    logic                       ad_valid, ad_ready, ad_done, ad_busy, bm_req, bm_ack, bq_req, bq_ack;
    logic [1:0]                 ad_op, ad_dop;
    logic [ZN_W-1:0]            ad_a, ad_b;
    logic [31:0]                ad_zones;
    logic [3:0]                 ad_status;
    logic [15:0]                ad_left;
    logic [7:0]                 bm_idx;
    logic [511:0]               bm_data;
    logic [NB_LG-1:0]           bq_block;
    map_t                       bq_map;
    phy_t                       bq_phy;
    logic                       lg_req, lg_ack, lg_none, lg_snap, lg_forget;
    logic [2:0]                 lg_page;
    logic [5:0]                 lg_beat;
    logic [511:0]               lg_data;
    logic [1:0]                 lg_grade;
    logic [15:0]                lg_interval;
    logic [10:0]                lg_kind;
    logic [14:0]                lg_cause;
    logic [4:0][31:0]           lg_count;
    logic [1:0]                 pe_valid, pe_uecc, pe_erased;
    logic [1:0][PAGE_W-1:0]     pe_page;
    logic [1:0][2:0]            pe_lvl, pe_ncorr;
    logic                       we_valid, we_ready, lv_valid, lv_ready, be_valid, be_ready, he_valid, he_ready, lk_event_valid;
    event_t                     we_event, lv_event, be_event, he_event;
    logic [3:0]                 lk_event_code;
    logic                       lm_we, lm_re;
    logic [7:0]                 lm_waddr, lm_raddr;
    logic [127:0]               lm_wdata, lm_rdata;

    hbf_route #(.CNT_W(CNT_W), .SEV_LG(SEV_LG), .WAIT_LG(WAIT_LG)) u_route (.rd_hold(rd_hold_d), .rd_none(rt_none), .*);
`ifdef MGT
    // hbf_mgt as it stands in the layout, with the registers at its pins. What the tests set or look at inside goes past them
`ifdef PAIR
    `define MGT_RTL u_mgt.u_rtl             // u_mgt is the finished netlist, with the RTL beside it (lay/flow/gate_test.py --pair)
`else
    `define MGT_RTL u_mgt
`endif
    `define CSR `MGT_RTL.u_csr
    `define LOG `MGT_RTL.u_log
    logic [2:0]                 lk_idx = 0;
    logic [31:0]                lk_word;
    always @(posedge clk) begin
        lk_idx  <= lk_idx + 1'b1;
        lk_word <= lk_stat[lk_idx + 3'd1];
    end
    hbf_mgt #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .ZB_LG(ZB_LG), .RST_GAP(RST_GAP), .TMO_LG(TMO_LG),
              .ASK_LG(ASK_LG), .OLD_LG(OLD_LG), .RUN_LG(RUN_LG), .US_NS(US_NS), .S_US(S_US)) u_mgt (.*,
              .m_dn_v(e_dn.v), .m_dn_kind(e_dn.kind), .m_dn_port(e_dn.port), .m_dn_d(e_dn.d), .m_w_new(e_dn.w_new),
              .m_r_free(e_dn.r_free), .m_b_free(e_dn.b_free), .flushing(e_dn.flushing), .ad_wait(e_dn.ad_wait),
              .cfg_free(e_dn.cfg_free), .m_up_v(l_up[0].v), .m_up_kind(l_up[0].kind), .m_up_port(l_up[0].port), .m_up_d(l_up[0].d),
              .m_ar_free(l_up[0].ar_free), .m_aw_free(l_up[0].aw_free), .m_w_go(l_up[0].w_go), .cfg_ask(l_up[0].cfg_ask),
              .tj(st_tj), .cattrip(), .light(), .severe(), .shutdown(), .thr_gap(), .thr_max_prog());
    assign {cfg_tttemp, cfg_shut, cfg_period, cfg_step, cfg_prop, cfg_gap_min, cfg_gap_max, cfg_max_prog} =
           {`MGT_RTL.cfg_tttemp, `MGT_RTL.cfg_shut, `MGT_RTL.cfg_period, `MGT_RTL.cfg_step, `MGT_RTL.cfg_prop, `MGT_RTL.cfg_gap_min, `MGT_RTL.cfg_gap_max, `MGT_RTL.cfg_max_prog};
    assign {lockout, ces_clr, lg_snap, lg_forget, lg_cause, he_ready, lg_grade, lg_interval, lg_kind} =
           {`CSR.lockout, `MGT_RTL.ces_clr, `MGT_RTL.lg_snap, `MGT_RTL.lg_forget, `MGT_RTL.lg_cause, `MGT_RTL.he_ready, `MGT_RTL.lg_grade, `MGT_RTL.lg_interval, `MGT_RTL.lg_kind};
`else
    `define CSR u_csr
    `define LOG u_log
    hbf_csr #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .ZB_LG(ZB_LG), .RST_GAP(RST_GAP), .TMO_LG(TMO_LG),
              .ASK_LG(ASK_LG), .OLD_LG(OLD_LG), .RUN_LG(RUN_LG)) u_csr (.*,
              .m_dn_v(e_dn.v), .m_dn_kind(e_dn.kind), .m_dn_port(e_dn.port), .m_dn_d(e_dn.d), .m_w_new(e_dn.w_new),
              .m_r_free(e_dn.r_free), .m_b_free(e_dn.b_free), .flushing(e_dn.flushing), .ad_wait(e_dn.ad_wait),
              .cfg_free(e_dn.cfg_free), .m_up_v(l_up[0].v), .m_up_kind(l_up[0].kind), .m_up_port(l_up[0].port), .m_up_d(l_up[0].d),
              .m_ar_free(l_up[0].ar_free), .m_aw_free(l_up[0].aw_free), .m_w_go(l_up[0].w_go), .cfg_ask(l_up[0].cfg_ask));
    hbf_log #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .US_NS(US_NS), .S_US(S_US)) u_log (.*);
    ram_1r1w #(.AW(8), .DW(128)) u_mem (.clk, .we(lm_we), .waddr(lm_waddr), .wdata(lm_wdata), .re(lm_re), .raddr(lm_raddr), .rdata(lm_rdata));
`endif

    // ------------------------------------------------------------ trace
    int cyc = 0, fd;
    string tf;
    initial begin
        if ($value$plusargs("trace=%s", tf) == 0) tf = "trace.txt";
        fd = $fopen(tf, "w");
    end
    function automatic bit pause(input logic [8:0] p);
        return ($urandom & 32'hFF) < 32'(p);
    endfunction
    function automatic int delay(input int most);
        return int'($urandom_range(32'(most), 0));
    endfunction
    function automatic logic [63:0] h64(input logic [63:0] x);
        logic [63:0] y;
        y = (x + 64'd1) * 64'h9E37_79B9_7F4A_7C15;
        return y ^ (y >> 31);
    endfunction
    function automatic logic [511:0] tag(input logic [1:0] p, input cmd_t c, input logic [7:0] n);
        for (int l = 0; l < 8; l++) tag[64*l +: 64] = {4'(l), p, n, c.id, c.addr};
    endfunction

    // ------------------------------------------------------------ host: the four ports
    typedef struct packed {logic last; logic [15:0] num; logic [511:0] data;} beat_t;
    cmd_t        arq [4][$], awq [4][$];
    beat_t       wq [4][$];
    logic [15:0] aw_num [4], aw_out [4];                    // write commands pushed; and given to the channel
    int          n_todo = 0;                                // commands without a complete answer
    logic [ID_W-1:0] bw_id [4][$];                          // writes that were taken and not answered yet, their numbers
    int          bw_n [4][$], bw_at [4], w_ends [4];        // commands taken, and complete data
    int          rn [4];
    logic [3:0]  r_same;
    logic [35:0] r_addr0 [4];
    logic [8:0]  r_user0 [4];

    always @(posedge clk) begin : host
        automatic cmd_t c;
        automatic beat_t w;
        automatic logic good;
        cyc <= cyc + 1;
        if (tr_flush) $fflush(fd);
        // what comes from Python
        if (pu_go && pu_kind == 4'd0) begin
            arq[pu_port].push_back(cmd_t'(pu_data[66:0]));
            n_todo = n_todo + 1;
        end
        if (pu_go && pu_kind == 4'd1) begin
            c = cmd_t'(pu_data[66:0]);
            awq[pu_port].push_back(c);
            aw_num[pu_port] = aw_num[pu_port] + 1'b1;
            n_todo = n_todo + 1;
            for (int i = 0; i <= int'(c.len); i++) begin
                w.last = i == int'(c.len);
                w.num  = aw_num[pu_port];
                w.data = c.user[1:0] == 2'b00 ? tag(pu_port, c, 8'(i)) : {pu_data[578:99], pu_data[98:67] + 32'(i) * 32'h1111_1111};
                wq[pu_port].push_back(w);
            end
        end
        for (int p = 0; p < 4; p++) begin
            if (!rst_n || lost) begin
                {ar_valid[p], aw_valid[p], w_valid[p], r_ready[p], b_ready[p]} <= '0;
                arq[p].delete(); awq[p].delete(); wq[p].delete();
                rn[p] = 0;
                n_todo = 0;
                aw_num[p] = '0;
                aw_out[p] = '0;
                bw_id[p].delete();
                bw_n[p].delete();
                bw_at[p] = 0;
                w_ends[p] = 0;
            end else begin
                if (aw_valid[p] && aw_ready[p]) begin
                    aw_out[p] = aw_out[p] + 1'b1;
                    bw_id[p].push_back(aw_id[p]);
                    bw_n[p].push_back(bw_at[p]);
                    bw_at[p] = bw_at[p] + 1;
                end
                if (tr_flash && ar_valid[p] && ar_ready[p]) $fwrite(fd, "H %0d 0 %0d %h %h %h\n", cyc, p, ar_id[p], ar_addr[p], ar_user[p]);
                if (tr_flash && aw_valid[p] && aw_ready[p]) $fwrite(fd, "H %0d 1 %0d %h %h %h\n", cyc, p, aw_id[p], aw_addr[p], aw_user[p]);
                if (!ar_valid[p] || ar_ready[p]) begin
                    ar_valid[p] <= 1'b0;
                    if (arq[p].size() != 0 && !h_stop[p] && !pause(p_ar)) begin
                        {ar_id[p], ar_addr[p], ar_len[p], ar_user[p]} <= arq[p].pop_front();
                        ar_valid[p] <= 1'b1;
                    end
                end
                if (!aw_valid[p] || aw_ready[p]) begin
                    aw_valid[p] <= 1'b0;
                    if (awq[p].size() != 0 && !h_stop[p] && !pause(p_aw)) begin
                        {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]} <= awq[p].pop_front();
                        aw_valid[p] <= 1'b1;
                    end
                end
                if (!w_valid[p] || w_ready[p]) begin
                    w_valid[p] <= 1'b0;
                    if (wq[p].size() != 0 && !pause(p_w) && !(w_late && 16'(aw_out[p] - wq[p][0].num) >= 16'h8000)) begin
                        w = wq[p].pop_front();
                        w_valid[p] <= 1'b1;
                        w_data[p]  <= w.data;
                        w_last[p]  <= w.last;
                    end
                end
                r_ready[p] <= !r_stop[p] && !pause(p_r);
                b_ready[p] <= !b_stop[p] && !pause(p_b);
                // answers
                if (r_valid[p] && r_ready[p]) begin
                    if (r_user[p][1:0] != 2'b00)
                        $fwrite(fd, "R %0d %0d %h %h %h %b %h\n", cyc, p, r_id[p], r_user[p], r_resp[p], r_last[p], r_data[p]);
                    else begin
                        if (rn[p] == 0) begin
                            r_same[p]  = 1'b1;
                            r_addr0[p] = r_data[p][35:0];
                            r_user0[p] = r_user[p];
                        end
                        good = r_resp[p] == (r_user[p][5:2] == '0 ? 3'd0 : 3'd2) && r_user[p] == r_user0[p]
                            && (r_data[p] == '0 || r_data[p] == tag(2'(p), {r_id[p], r_addr0[p], 17'd0}, 8'(rn[p])))
                            && (r_data[p] == '0) == (r_user[p][5:2] inside {4'h2, 4'h9, 4'hA});
                        r_same[p] = r_same[p] && good;
                        if (r_last[p])
                            $fwrite(fd, "F %0d %0d %h %h %0d %b %h\n", cyc, p, r_id[p], r_user[p], rn[p] + 1, r_same[p], r_addr0[p]);
                    end
                    rn[p] = r_last[p] ? 0 : rn[p] + 1;
                    if (r_last[p]) n_todo = n_todo - 1;
                end
                if (b_valid[p] && b_ready[p]) begin
                    $fwrite(fd, "B %0d %0d %h %h %h\n", cyc, p, b_id[p], b_user[p], b_resp[p]);
                    n_todo = n_todo - 1;
                    for (int i = 0; i < bw_id[p].size(); i++)
                        if (bw_id[p][i] == b_id[p]) begin
                            if (bw_n[p][i] >= w_ends[p]) $error("port %0d: a write was answered before its last data", p);
                            bw_id[p].delete(i);
                            bw_n[p].delete(i);
                            break;
                        end
                end
                if (w_valid[p] && w_ready[p] && w_last[p]) w_ends[p] = w_ends[p] + 1;
            end
        end
    end

    // ------------------------------------------------------------ flash
    cmd_t        fr [4][$], fb [4][$], fw [4][$];
    int          fr_t [4][$], fb_t [4][$];
    cmd_t        rc [4];
    logic [7:0]  rb [4], wb [4];
    logic [3:0]  rc_v = '0;
    int          f_open;                                    // flash commands under way
    int          n_rd, rd_rest;                             // reads among them; cycles until the read path is idle
    function automatic int choose(input cmd_t q [$], input int t [$]);
        int i;
        if (q.size() == 0) return -1;
        i = int'($urandom_range(32'(q.size() - 1), 0));
        for (int j = 0; j < i; j++) if (q[j].id == q[i].id) i = 0;
        return t[i] <= cyc ? i : -1;
    endfunction
    function automatic logic [3:0] f_status(input logic [ADDR_W-1:0] a);    // what flash says about a page: 0, 4, 5 or 8
        case (h64(64'(a[35:12])) & 64'd15)
            64'd1:   return 4'h4;
            64'd2:   return 4'h5;
            64'd3:   return 4'h8;
            default: return 4'h0;
        endcase
    endfunction
    always @(posedge clk) begin : flash
        automatic int i;
        automatic cmd_t c;
        automatic logic rv, bv;                             // valid of the next cycle
        f_open = 0;
        n_rd   = 0;
        for (int p = 0; p < 4; p++) begin
            if (!rst_n) begin
                {f_ar_ready[p], f_aw_ready[p], f_w_ready[p], f_r_valid[p], f_b_valid[p]} <= '0;
                {rv, bv, rc_v[p]} = '0;
                fr[p].delete(); fr_t[p].delete(); fb[p].delete(); fb_t[p].delete(); fw[p].delete();
                wb[p] = '0;
            end else begin
                if (f_ar_valid[p] && f_ar_ready[p]) begin
                    c = {f_ar_id[p], f_ar_addr[p], f_ar_len[p], f_ar_user[p]};
                    fr[p].push_back(c);
                    fr_t[p].push_back(cyc + delay(f_lat));
                    if (c.user[1:0] != 2'b00) $error("flash read with type %b", c.user[1:0]);
                    if (tr_flash) $fwrite(fd, "a %0d %0d %h %h %0d %h\n", cyc, p, c.id, c.addr, c.len, c.user);
                end
                if (f_aw_valid[p] && f_aw_ready[p]) begin
                    c = {f_aw_id[p], f_aw_addr[p], f_aw_len[p], f_aw_user[p]};
                    fw[p].push_back(c);
                    if (c.user[1:0] != 2'b00) $error("flash write with type %b", c.user[1:0]);
                    if (tr_flash) $fwrite(fd, "w %0d %0d %h %h %0d %h\n", cyc, p, c.id, c.addr, c.len, c.user);
                end
                if (f_w_valid[p] && f_w_ready[p]) begin
                    if (fw[p].size() == 0) $error("flash data without a command");
                    else begin
                        if (!f_flushing && f_w_data[p] != tag(2'(p), fw[p][0], wb[p])) $error("port %0d: wrong flash data, beat %0d", p, wb[p]);
                        if (f_w_last[p] != (wb[p] == fw[p][0].len)) $error("port %0d: wlast in the wrong place", p);
                        wb[p] = wb[p] + 1'b1;
                        if (f_w_last[p]) begin
                            fb[p].push_back(fw[p].pop_front());
                            fb_t[p].push_back(cyc + delay(f_lat));
                            wb[p] = '0;
                        end
                    end
                end
                // reads: one burst after the other
                rv = f_r_valid[p];
                bv = f_b_valid[p];
                if (f_r_valid[p] && f_r_ready[p]) begin
                    rv = 1'b0;
                    if (f_r_last[p]) rc_v[p] = 1'b0;
                    rb[p] = rb[p] + 1'b1;
                end
                if (!rc_v[p] && !f_hold[p]) begin
                    i = choose(fr[p], fr_t[p]);
                    if (i >= 0) begin
                        rc[p] = fr[p][i];
                        fr[p].delete(i);
                        fr_t[p].delete(i);
                        rc_v[p] = 1'b1;
                        rb[p] = '0;
                    end
                end
                if (rc_v[p] && !rv && !pause(p_fr)) begin
                    rv = 1'b1;
                    f_r_id[p]   <= rc[p].id;
                    f_r_data[p] <= tag(2'(p), rc[p], rb[p]);
                    f_r_user[p] <= {3'd0, f_status(rc[p].addr), 2'b00};
                    f_r_resp[p] <= f_status(rc[p].addr) == '0 ? RESP_OKAY : RESP_SLVERR;
                    f_r_last[p] <= rb[p] == rc[p].len;
                end
                if (f_b_valid[p] && f_b_ready[p]) bv = 1'b0;
                if (!bv && !f_hold[p] && !pause(p_fr)) begin
                    i = choose(fb[p], fb_t[p]);
                    if (i >= 0) begin
                        bv = 1'b1;
                        f_b_id[p]   <= fb[p][i].id;
                        f_b_user[p] <= {fb[p][i].addr[8:6], f_status(fb[p][i].addr), 2'b00};    // three bits say which one it was
                        f_b_resp[p] <= f_status(fb[p][i].addr) == '0 ? RESP_OKAY : RESP_SLVERR;
                        fb[p].delete(i);
                        fb_t[p].delete(i);
                    end
                end
                f_r_valid[p]  <= rv;
                f_b_valid[p]  <= bv;
                f_ar_ready[p] <= !pause(p_fa);
                f_aw_ready[p] <= !pause(p_fa);
                f_w_ready[p]  <= !pause(p_fa);
            end
            f_open += fr[p].size() + fw[p].size() + fb[p].size() + int'(rc_v[p]) + int'(bv);
            n_rd   += fr[p].size() + int'(rc_v[p]);
        end
        if (n_rd != 0)        rd_rest = delay(d_rest);
        else if (rd_rest > 0) rd_rest = rd_rest - 1;
        rc_idle <= n_rd == 0 && rd_rest == 0;
    end

    // ------------------------------------------------------------ always-on registers
    logic [31:0] aon [256];
    int          ao_t;
    logic        ao_on;
    always @(posedge clk) begin : always_on
        ao_ack <= 1'b0;
        if (pu_go && pu_kind == 4'd6) aon[pu_data[39:32]] <= pu_data[31:0];
        if (!rst_n) ao_on <= 1'b0;
        else if (!ao_on) begin
            if (ao_valid && !ao_ack) begin
                ao_on <= 1'b1;
                ao_t  <= delay(d_ao);
            end
        end else if (ao_t > 0) ao_t <= ao_t - 1;
        else if (!ao_dead) begin
            ao_ack   <= 1'b1;
            ao_rdata <= aon[ao_addr[9:2]];
            if (ao_we) aon[ao_addr[9:2]] <= ao_wdata;
            ao_on    <= 1'b0;
            $fwrite(fd, "O %0d %b %h %h\n", cyc, ao_we, ao_addr, ao_we ? ao_wdata : aon[ao_addr[9:2]]);
        end
    end

    // ------------------------------------------------------------ sideband
    typedef struct packed {logic we; logic mmio; logic [19:0] addr; logic [31:0] data;} sb_t;
    sb_t         sbq [$];
    int          n_side = 0;
    always @(posedge clk) begin : sideband
        automatic sb_t s;
        if (pu_go && pu_kind == 4'd2) begin
            sbq.push_back(sb_t'(pu_data[53:0]));
            n_side = n_side + 1;
        end
        if (!rst_n) begin
            sb_valid <= 1'b0;
            sbq.delete();
            n_side = 0;
        end else begin
            if (sb_valid && sb_ack) begin
                n_side = n_side - 1;
                $fwrite(fd, "S %0d %b %b %h %h %h %b\n", cyc, sb_we, sb_mmio, sb_addr, sb_wdata, sb_rdata, sb_err);
            end
            if (!sb_valid || sb_ack) begin
                sb_valid <= 1'b0;
                if (sbq.size() != 0 && !pause(p_sb)) begin
                    s = sbq.pop_front();
                    {sb_we, sb_mmio, sb_addr, sb_wdata} <= s;
                    sb_valid <= 1'b1;
                end
            end
        end
    end

    // ------------------------------------------------------------ block management: a Secure Erase and one other job side by side
    int          er_t, sj_t, ask_t, sj_n;
    logic        er_on, sj_on;
    logic [1:0]  sj_op;
    logic [ZN_W-1:0] sj_a, sj_b;
    assign ad_busy = er_on;
    assign ad_left = er_on ? 16'(er_t) : '0;
    always @(posedge clk) begin : jobs
        ad_done <= 1'b0;
        if (!rst_n) begin
            {er_on, sj_on, ad_ready} <= '0;
            ask_t <= 0;
            sj_n = 0;
        end else begin
            ad_ready <= 1'b0;
            if (ad_valid && !ad_ready) begin
                if (ask_t > 0) ask_t <= ask_t - 1;
                else if (!ad_hold && run && !(ad_op == AD_ERASE ? er_on : sj_on)) ad_ready <= 1'b1;
            end else ask_t <= delay(d_ask);
            if (ad_valid && ad_ready) begin
                $fwrite(fd, "J %0d %0d %0d %0d %h\n", cyc, ad_op, ad_a, ad_b, ad_zones);
                if (ad_op == AD_ERASE) begin
                    er_on <= 1'b1;
                    er_t  <= 20 + delay(20 * d_ad);
                end else begin
                    sj_on <= 1'b1;
                    sj_op <= ad_op;
                    sj_a  <= ad_a;
                    sj_b  <= ad_b;
                    sj_t  <= 1 + delay(d_ad);
                    sj_n  = sj_n + 1;
                end
            end
            if (sj_on && sj_t > 0 && !sj_hold) sj_t <= sj_t - 1;
            if (er_on && er_t > 0 && !er_hold) er_t <= er_t - 1;
            if (sj_on && sj_t == 0 && !sj_hold) begin
                $fwrite(fd, "D %0d %0d %0d %0d\n", cyc, sj_op, sj_a, sj_b);
                sj_on     <= 1'b0;
                ad_done   <= 1'b1;
                ad_dop    <= sj_op;
                ad_status <= sj_n == ad_bad_at ? ad_bad_s : 4'd0;
            end else if (er_on && er_t == 0) begin
                er_on     <= 1'b0;
                ad_done   <= 1'b1;
                ad_dop    <= AD_ERASE;
                ad_status <= ad_bad_e;
            end
        end
    end
    // bitmap and table entries
    int          bm_t, bq_t;
    logic        bm_on, bq_on;
    always @(posedge clk) begin : tables
        bm_ack <= 1'b0;
        bq_ack <= 1'b0;
        if (!rst_n) {bm_on, bq_on} <= '0;
        else begin
            if (!bm_on) begin
                bm_on <= bm_req && !bm_ack && run;
                bm_t  <= delay(8 * d_bq);
            end else if (bm_t > 0) bm_t <= bm_t - 1;
            else if (!bm_dead) begin
                bm_ack <= 1'b1;
                bm_on  <= 1'b0;
                for (int l = 0; l < 8; l++) bm_data[64*l +: 64] <= h64(64'h1000 + 64'(8 * int'(bm_idx) + l));
            end
            if (!bq_on) begin
                bq_on <= bq_req && !bq_ack && run;
                bq_t  <= delay(d_bq);
            end else if (bq_t > 0) bq_t <= bq_t - 1;
            else if (!bq_dead) begin
                bq_ack <= 1'b1;
                bq_on  <= 1'b0;
                bq_map <= $bits(map_t)'(h64(64'h20000 + 64'(bq_block)));
                bq_phy <= $bits(phy_t)'(h64(64'h40000 + 64'(bq_block)));
            end
        end
    end

    // ------------------------------------------------------------ events
    typedef struct packed {logic uecc; logic erased; logic [2:0] ncorr; logic [2:0] lvl; logic [PAGE_W-1:0] page;} pg_t;
    event_t      evq [4][$];
    pg_t         pgq [2][$];
    logic [3:0]  lkq [$];
    int          pg_t0 [2], lk_t0 = 0;
    logic [3:0]  ev_v, ev_r;
    event_t [3:0] ev_e;
    int          n_ev = 0;                                  // events that are still in these lists
    assign ev_r = {he_ready, be_ready, lv_ready, we_ready};
    assign {he_valid, be_valid, lv_valid, we_valid} = ev_v;
    assign {he_event, be_event, lv_event, we_event} = ev_e;
    always @(posedge clk) begin : events
        automatic pg_t g;
        automatic logic [3:0] k;
        automatic logic both;
        if (pu_go && pu_kind == 4'd3) evq[pu_port].push_back(event_t'(pu_data[43:0]));
        if (pu_go && pu_kind == 4'd4) pgq[pu_port[0]].push_back(pg_t'(pu_data[30:0]));
        if (pu_go && pu_kind == 4'd5) lkq.push_back(pu_data[3:0]);
        n_ev = lkq.size();
        for (int s = 0; s < 4; s++) begin
            if (!rst_n) begin
                ev_v[s] <= 1'b0;
                evq[s].delete();
            end else begin
                if (ev_v[s] && ev_r[s]) $fwrite(fd, "E %0d %0d %h\n", cyc, s, ev_e[s]);
                if (!ev_v[s] || ev_r[s]) begin
                    ev_v[s] <= 1'b0;
                    if (evq[s].size() != 0 && !pause(p_ev)) begin
                        ev_e[s] <= evq[s].pop_front();
                        ev_v[s] <= 1'b1;
                    end
                end
            end
            n_ev += evq[s].size() + int'(ev_v[s]);
        end
        both = pgq[0].size() != 0 && pgq[1].size() != 0 && cyc >= pg_t0[0] && cyc >= pg_t0[1];
        for (int c = 0; c < 2; c++) begin
            pe_valid[c] <= 1'b0;
            if (!rst_n) begin
                pgq[c].delete();
                pg_t0[c] <= 0;
            end else if (pe_both ? both : cyc >= pg_t0[c] && pgq[c].size() != 0 && !pause(p_ev)) begin
                g = pgq[c].pop_front();
                pe_valid[c] <= 1'b1;
                {pe_uecc[c], pe_erased[c], pe_ncorr[c], pe_lvl[c], pe_page[c]} <= g;
                pg_t0[c] <= cyc + pe_gap;
                $fwrite(fd, "P %0d %0d %h\n", cyc, c, g);
            end
            n_ev += pgq[c].size();
        end
        lk_event_valid <= 1'b0;
        if (!rst_n) lkq.delete();
        else if (cyc >= lk_t0 && lkq.size() != 0 && !pause(p_ev)) begin
            k = lkq.pop_front();
            lk_t0 <= cyc + lk_gap;
            lk_event_valid <= 1'b1;
            lk_event_code  <= k;
            $fwrite(fd, "K %0d %h\n", cyc, k);
        end
    end

    // ------------------------------------------------------------ levels and pulses worth writing down
    logic [5:0] lv_now, lv_was;
    assign lv_now = {lockout, irq, stop_req, en, rst_req, flushing};
    always @(posedge clk) begin : levels
        lv_was <= lv_now;
        if (rst_n && lv_now != lv_was) $fwrite(fd, "X %0d %b %0d\n", cyc, lv_now, rst_type);
        if (rst_n && (ces_clr || lg_snap || lg_forget)) $fwrite(fd, "Y %0d %b%b%b\n", cyc, ces_clr, lg_snap, lg_forget);
        if (rst_n && lg_cause != '0) $fwrite(fd, "C %0d %h\n", cyc, lg_cause);
        if (rst_n && `CSR.jb_go) $fwrite(fd, "G %0d\n", cyc);
        if (rst_n && `CSR.u_regs.clear != '0) $fwrite(fd, "I %0d %h\n", cyc, `CSR.u_regs.clear);
    end

    // numbers that nobody can wait for: time and entries just before they turn round
    logic        far = 0;
    logic [47:0] far_us = 0;
    logic [31:0] far_n = 0;
    always @(negedge clk) if (far) begin
        `LOG.us    = far_us;
        `LOG.n_err = far_n;
        `LOG.w_err = 1'b1;
    end

    // the settings of the read path stand still while flash commands are under way and until the read path is idle, which may take longer
    a_steady: assert property (@(posedge clk) disable iff (!rst_n) f_ar_valid != '0 || f_aw_valid != '0 || f_open != 0 || !rc_idle |=>
                               $stable({cfg_retry_host, cfg_max_lvl, cfg_cecc_thr, cfg_batch_wait}))
        else $error("read settings changed under way");
    // while two zones are exchanged no flash read is under way: it could get the data of the other one. Only an exchange that
    // takes too long has to let them go on
    int  xch_t;
    always @(posedge clk) xch_t <= `CSR.u_job.remap ? xch_t + 1 : 0;
    a_alone: assert property (@(posedge clk) disable iff (!rst_n)
                              ((ad_valid && ad_op == AD_SWAP) || (sj_on && sj_op == AD_SWAP)) && xch_t < (1 << RUN_LG)
                              |-> f_ar_valid == '0 && n_rd == 0 && rc_idle)
        else $error("a flash read beside an exchange of zones");
    // The answer of the exchange before may still be on its way. With the pause that hbf_csr needs between two commands no wire is long
    // enough for harm, but hbf_csr_job must not rely on that pause
    a_rise:  assert property (@(posedge clk) disable iff (!rst_n) $rose(rd_hold) |-> !$past(rd_none))
        else $error("rd_hold rises while rd_none is 1 from the exchange before");
    // hbf_csr waits for rd_none and for rd_idle; each of them has to be right by itself
    a_none:  assert property (@(posedge clk) disable iff (!rst_n) rt_none |-> f_ar_valid == '0 && n_rd == 0)
        else $error("rd_none with a flash read under way");
    // a flush, however short, is over when nothing from before is left
    a_clean: assert property (@(posedge clk) disable iff (!rst_n) flushing |=> flushing || (r_valid == '0 && b_valid == '0))
        else $error("an answer from before the flush comes out behind it");
    // offers of the route are not taken back
    for (genvar p = 0; p < 4; p++) begin : keep
        a_ar: assert property (@(posedge clk) disable iff (!rst_n) f_ar_valid[p] && !f_ar_ready[p] |=> f_ar_valid[p]
                               && $stable({f_ar_id[p], f_ar_addr[p], f_ar_len[p], f_ar_user[p]}));
        a_aw: assert property (@(posedge clk) disable iff (!rst_n) f_aw_valid[p] && !f_aw_ready[p] |=> f_aw_valid[p]
                               && $stable({f_aw_id[p], f_aw_addr[p], f_aw_len[p], f_aw_user[p]}));
        a_w:  assert property (@(posedge clk) disable iff (!rst_n) f_w_valid[p] && !f_w_ready[p] |=> f_w_valid[p] && $stable(f_w_last[p])
                               && (f_flushing || $stable(f_w_data[p])));
        // but for a lost link: nobody looks at them then
        a_r:  assert property (@(posedge clk) disable iff (!rst_n) r_valid[p] && !r_ready[p] |=> flushing || (r_valid[p]
                               && $stable({r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]})));
        a_b:  assert property (@(posedge clk) disable iff (!rst_n) b_valid[p] && !b_ready[p] |=> flushing || (b_valid[p]
                               && $stable({b_id[p], b_resp[p], b_user[p]})));
        a_no: assert property (@(posedge clk) disable iff (!rst_n) f_flushing |-> !r_valid[p] && !b_valid[p]) else $error("an answer in a flush");
    end
endmodule

`ifdef HEAT
// Stands in for hbf_therm inside hbf_mgt: here the tests set the heat by hand
module hbf_therm
    import hbf_mgt_pkg::*;
(
    input  wire                 clk, rst_n, cold, armed, ces_clr, he_ready,
    input  wire  [7:0]          tj, cfg_shut, cfg_step, cfg_prop, cfg_max_prog,
    input  wire  [23:0]         cfg_tttemp, cfg_period,
    input  wire  [15:0]         cfg_gap_min, cfg_gap_max,
    output logic [15:0]         thr_gap, st_share,
    output logic [7:0]          thr_max_prog, st_tj,
    output logic                light, severe, cattrip, shutdown, ces, he_valid,
    output event_t              he_event
);
    assign {light, severe, shutdown, ces, st_tj, st_share} = {tb_hbf_csr.light, tb_hbf_csr.severe, tb_hbf_csr.shutdown, tb_hbf_csr.ces, tb_hbf_csr.st_tj, tb_hbf_csr.st_share};
    assign {he_valid, he_event} = {tb_hbf_csr.he_valid, tb_hbf_csr.he_event};
    assign {thr_gap, thr_max_prog, cattrip} = '0;
endmodule
`endif
`default_nettype wire
