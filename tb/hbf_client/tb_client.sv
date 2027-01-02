// The real weight reader in front of a real HBF channel: experts of full size, layer after layer.
//
//   NPU side: m4_slice (four hbf_rd_lane, weight_stage, two FP4 tiles) and hbm_model, or with NPU_LANES only the four
//             lanes and a sink that compares every beat, for long runs
//        |  reader                                            control processor: npu_copy, registers over the sideband
//        +------------------ npu_hbf_join ----------------------+
//                                 | four AXI ports
//                              hbf_side: read path or complete channel, link, core dies
//
// mon_pages counts at the ports of the reader, outside every design. As in tb/tb_m4.sv the bench announces the parts of a
// layer in flash order (GU0, GU1, D0, GU2, D1, ...) and says when their tokens are there:
//   gate+up of layer L : cfg_att cycles after the last result of layer L-1 (layer 0: cfg_first after go)
//   down of expert e   : cfg_gather cycles after the last gate+up result of e
// Expert e of layer l is read at lane page ((l * experts + e) mod cfg_kinds) * cfg_pitch.
`default_nettype none
module tb_client #(
    parameter int ROWS = 2, BANK_LG = 5, SLOT_LG = 6, MEM_LG = 17, XA_W = 11, HA_W = 17, FIFO_LG = 9, PART_LG = 6,
    parameter int BLK_LG = 10, LB_W = 6, SPARES = 4, STAGES = 4,        // of the complete channel
    parameter int HM_LG = 18                                            // memory of the copy engine, 64-byte words
) (
    input  wire         clk,
    input  wire         rst_n,                          // of the NPU side
    input  wire         pwr_n, hbf_rst_n,               // of the HBF side
    // core dies and link
    input  wire  [15:0] cfg_tr, cfg_tr_blk, cfg_tr_wl, cfg_lat,
    input  wire  [31:0] cfg_tprog, cfg_ters, cfg_rber,
    input  wire  [9:0]  cfg_shift_pm, cfg_stall_pm, cfg_pfail_pm, cfg_rate, cfg_hold_pm,
    input  wire         bk_valid,
    input  wire  [2:0]  bk_op,
    input  wire  [31:0] bk_page, bk_data,
    input  wire  [7:0]  tj,
    output logic        run, irq,
    output logic [31:0] senses, opens,
    output logic [47:0] sense_ns,
    // control processor: jobs of the copy engine and registers
    input  wire         w_go, r_go,
    input  wire  [35:0] w_addr0, w_step, w_span, r_addr0, r_step, r_span,
    input  wire  [7:0]  w_len, w_most, r_len, r_most,
    input  wire  [8:0]  w_user, r_user,
    input  wire  [31:0] w_mem, w_mstep, w_n, w_gap, r_mem, r_mstep, r_n, r_gap,
    output logic        w_busy, r_busy,
    output logic [31:0] w_done, w_bad, r_done, r_bad,
    input  wire         hm_we,
    input  wire  [31:0] hm_addr,
    input  wire  [511:0] hm_d,
    output logic [511:0] hm_q,
    input  wire         sb_go, sb_we, sb_mmio,          // one access per rising edge of sb_go
    input  wire  [19:0] sb_addr,
    input  wire  [31:0] sb_wdata,
    output logic        sb_done, sb_bad,
    output logic [31:0] sb_q,
    // expert stream
    input  wire         again,                          // 1: reader, monitor and sequencer in reset, for one more stream
    input  wire         go,
    input  wire         cfg_stage,
    input  wire  [31:0] cfg_ring,                       // 256-byte words, at most 2**HA_W
    input  wire         cfg_s32,
    input  wire  [1:0][5:0]  cfg_grps,
    input  wire  [1:0][6:0]  cfg_units,
    input  wire  [1:0][5:0]  cfg_pad,
    input  wire  [1:0][15:0] cfg_pages,
    input  wire  [9:0]  cfg_hrate, cfg_hlat,
    input  wire  [7:0]  cfg_layers, cfg_experts,
    input  wire  [31:0] cfg_first, cfg_att, cfg_gather,
    input  wire  [15:0] cfg_kinds,                      // so many different experts lie in flash
    input  wire  [21:0] cfg_pitch,                      // lane pages from one to the next
    input  wire  [6:0]  cfg_tok,
    input  wire  [9:0]  cfg_use,                        // NPU_LANES: bytes per cycle that the sink takes, 0: all
    input  wire         x_we,
    input  wire  [$clog2(ROWS)-1:0] x_row,
    input  wire  [XA_W-1:0] x_addr,
    input  wire  [71:0] x_data,
    output logic [31:0] n_y, n_hw, n_hr, cycles,
    output logic [31:0] n_wrong,                        // NPU_LANES: beats that differ from the image
    output logic        done,
    // events of the lanes
    output logic [31:0] n_fatal, n_refresh,
    output logic [3:0]  ev_code,
    output logic [23:0] ev_page,                        // of the last lost page
    // mon_pages
    input  wire         flush,
    output logic [31:0] n_cmd, n_page, n_beat, n_again, n_later, n_advice, n_lost, now, t_first, t_last,
    output logic [15:0] open, open_max,
    output logic [47:0] open_sum
);
    logic [3:0]         rav, rar, rrv, rrr, cav, car, crv, crr, arv, arr, rv, rr, rl, awv, awr, wv, wr, wl, bv, br;
    logic [3:0][13:0]   rai, cai, ari, ri, awi, bi;
    logic [3:0][35:0]   raa, caa, ara, awa;
    logic [3:0][7:0]    ral, cal, arl, awl;
    logic [3:0][8:0]    rau, cau, aru, ru, awu, bu;
    logic [3:0][511:0]  rd, wd;
    logic [3:0]         evf, evr;
    logic [3:0][3:0]    evc;
    logic [3:0][21:0]   evp;

    logic               st_n;
    // Random start values. A simulation begins with the resets and the clock at random levels too, so the first edge can come
    // with rst_n = 1, and a reset synchroniser (pe_group_fp4, hbf_rd_core, hbf_rst_way) keeps the block behind it out of reset
    // until an edge has passed. In that time the registers of the blocks hold values that no reset and no clock has made: a
    // check that looks at them says nothing, and the bench would write them into its logs as results. So nothing leaves reset,
    // and no check counts, before SETTLE edges in a row with all three resets low. Nothing runs without checks.
    // One limit: $assertoff at time 0 also silences the parameter checks that a block writes as `initial assert` (hbf_rd_core has two,
    // for RST_D and UE_RET). This bench builds legal values only.
    localparam int SETTLE = 4;
    int         settled;
    logic       live, rst_i, hbf_rst_i, pwr_i;
    initial begin settled = 0; $assertoff; end
    /* verilator lint_off SYNCASYNCNET */
    always @(posedge clk)
        if (settled < SETTLE) begin
            settled = rst_n || hbf_rst_n || pwr_n ? 0 : settled + 1;
            if (settled == SETTLE) $asserton;
        end
    /* verilator lint_on SYNCASYNCNET */
    assign live      = settled == SETTLE;
    assign rst_i     = rst_n && live;
    assign hbf_rst_i = hbf_rst_n && live;
    assign pwr_i     = pwr_n && live;
    assign st_n      = rst_i && !again;

    // ------------------------------------------------------------ HBF side
    logic        sb_valid, sb_ack, sb_err, sb_go_q;
    logic [31:0] sb_rdata;
    hbf_side #(.PL_LG(BANK_LG + 2), .MEM_LG(MEM_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(STAGES)) u_hbf (
        .clk, .pwr_n(pwr_i), .rst_n(hbf_rst_i), .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_tprog, .cfg_ters, .cfg_rber, .cfg_shift_pm, .cfg_stall_pm, .cfg_pfail_pm,
        .bk_valid, .bk_op, .bk_page, .bk_data, .cfg_lat, .cfg_rate,
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arl), .ar_user(aru),
        .r_valid(rv), .r_ready(rr), .r_id(ri), .r_data(rd), .r_last(rl), .r_user(ru),
        .aw_valid(awv), .aw_ready(awr), .aw_id(awi), .aw_addr(awa), .aw_len(awl), .aw_user(awu),
        .w_valid(wv), .w_ready(wr), .w_data(wd), .w_last(wl), .b_valid(bv), .b_ready(br), .b_id(bi), .b_user(bu),
        .sb_valid, .sb_ack, .sb_we, .sb_mmio, .sb_addr, .sb_wdata, .sb_rdata, .sb_err, .irq, .tj, .run, .senses, .opens, .sense_ns);

    npu_hbf_join u_join (
        .clk, .rst_n(rst_i),
        .rd_ar_valid(rav), .rd_ar_ready(rar), .rd_ar_id(rai), .rd_ar_addr(raa), .rd_ar_len(ral), .rd_ar_user(rau), .rd_r_valid(rrv), .rd_r_ready(rrr),
        .cp_ar_valid(cav), .cp_ar_ready(car), .cp_ar_id(cai), .cp_ar_addr(caa), .cp_ar_len(cal), .cp_ar_user(cau), .cp_r_valid(crv), .cp_r_ready(crr),
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arl), .ar_user(aru), .r_valid(rv), .r_ready(rr), .r_id(ri));

    npu_copy #(.HM_LG(HM_LG)) u_copy (
        .clk, .rst_n(rst_i), .w_go, .w_addr0, .w_step, .w_len, .w_user, .w_mem, .w_mstep, .w_n, .w_gap, .w_span, .w_most, .w_busy, .w_done, .w_bad,
        .r_go, .r_addr0, .r_step, .r_len, .r_user, .r_mem, .r_mstep, .r_n, .r_gap, .r_span, .r_most, .r_busy, .r_done, .r_bad, .cfg_hold_pm,
        .hm_we, .hm_addr, .hm_d, .hm_q,
        .ar_valid(cav), .ar_ready(car), .ar_id(cai), .ar_addr(caa), .ar_len(cal), .ar_user(cau), .r_valid(crv), .r_ready(crr), .r_id(ri), .r_data(rd), .r_st(ru),
        .aw_valid(awv), .aw_ready(awr), .aw_id(awi), .aw_addr(awa), .aw_len(awl), .aw_user(awu), .wd_valid(wv), .wd_ready(wr), .wd_data(wd), .wd_last(wl),
        .b_valid(bv), .b_ready(br), .b_id(bi), .b_user(bu));

    mon_pages #(.PL_LG(BANK_LG + 2)) u_mon (
        .clk, .rst_n(st_n), .flush, .ar_valid(rav), .ar_ready(rar), .ar_id(rai), .ar_addr(raa), .ar_len(ral), .ar_user(rau),
        .r_valid(rrv), .r_ready(rrr), .r_id(ri), .r_user(ru),
        .n_cmd, .n_page, .n_beat, .n_again, .n_later, .n_advice, .n_lost, .now, .t_first, .t_last, .open, .open_max, .open_sum);

    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            sb_valid <= 1'b0; sb_go_q <= 1'b0; sb_done <= 1'b0; sb_bad <= 1'b0; sb_q <= '0;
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

    always_ff @(posedge clk or negedge st_n)
        if (!st_n) {n_fatal, n_refresh, cycles, ev_code, ev_page} <= '0;
        else begin
            cycles    <= cycles + 1;
            n_fatal   <= n_fatal + 32'($countones(evf));
            n_refresh <= n_refresh + 32'($countones(evr));
            for (int p = 0; p < 4; p++) if (evf[p]) {ev_code, ev_page} <= {evc[p], evp[p], 2'(p)};
        end

    // ------------------------------------------------------------ announce parts in flash order
    // step 0: GU0, then GU1 D0 GU2 D1 ... and D(n-1) at the end
    logic        ptv, ptr, ptk;
    logic [21:0] ptp;
    int          an_l, an_s, an_e;                      // layer, step 0..2n-1, expert
    always_comb begin
        if (an_s == 0)                              begin ptk = 1'b0; an_e = 0; end
        else if (an_s == 2*int'(cfg_experts) - 1)   begin ptk = 1'b1; an_e = int'(cfg_experts) - 1; end
        else if (an_s % 2 == 1)                     begin ptk = 1'b0; an_e = (an_s + 1) / 2; end
        else                                        begin ptk = 1'b1; an_e = an_s / 2 - 1; end
        ptp = 22'(((an_l * int'(cfg_experts) + an_e) % int'(cfg_kinds)) * int'(cfg_pitch)) + (ptk ? 22'(cfg_pages[0]) : 22'd0);
        ptv = go && an_l < int'(cfg_layers);
    end
    always_ff @(posedge clk or negedge st_n)
        if (!st_n) begin
            an_l <= 0; an_s <= 0;
        end else if (ptv && ptr) begin
            if (an_s == 2*int'(cfg_experts) - 1) begin an_s <= 0; an_l <= an_l + 1; end
            else an_s <= an_s + 1;
        end

    // ------------------------------------------------------------ traffic per microsecond, in GB/s
    int     ft, us, c_hbf, q_hw, q_hr;
    longint tnow;
    string  tn;
    initial begin
        if (!$value$plusargs("trace=%s", tn)) tn = "trace.log";
        ft = $fopen(tn, "w");
    end
    always_ff @(posedge clk or negedge st_n)
        if (!st_n) begin
            tnow = 0; us = 0; c_hbf = 0; q_hw = 0; q_hr = 0;
        end else begin
            tnow++;
            c_hbf += $countones(rrv & rrr);
            if (flush) $fflush(ft);
            if (tnow % 1000 == 0) begin
                $fwrite(ft, "%0d %0d %0d %0d\n", us, c_hbf*64/1000, (int'(n_hw)-q_hw)*256/1000, (int'(n_hr)-q_hr)*256/1000);
                us++; c_hbf = 0; q_hw = int'(n_hw); q_hr = int'(n_hr);
            end
        end
    final $fclose(ft);

`ifndef NPU_LANES
    // ------------------------------------------------------------ the NPU slice
    logic               hwv, hwr, hrv, hrr, hdv, tkv, tkr, nxv;
    logic [HA_W:0]      hwa, hra;
    logic [2047:0]      hwd, hdd;
    logic [PART_LG-1:0] pts, tks, nxs;
    logic [XA_W-1:0]    tkx;
    logic [PART_LG+1:0] tkg;                            // name of a lot of tokens, a running number; its results bring it back
    logic [3:0]         x_v;                            // one word per bank of the slice and cycle; the bench writes one in all
    logic [1:0]         yv, evt;
    logic [1:0][PART_LG+2:0] ytag;
    logic [1:0][5:0]    ygrp;
    logic [1:0][6:0]    yrow;
    logic [1:0][3:0][7:0][57:0] yd;
    assign evc     = '0;                                // the slice does not lead these out
    assign evp     = '0;
    assign n_wrong = '0;
    hbm_model #(.A_W(HA_W + 1)) u_hbm (
        .clk, .rst_n(st_n), .cfg_rate(cfg_hrate), .cfg_lat(cfg_hlat), .cfg_stop_pm('0), .w_valid(hwv), .w_ready(hwr), .w_addr(hwa), .w_data(hwd),
        .r_valid(hrv), .r_ready(hrr), .r_addr(hra), .d_valid(hdv), .d_data(hdd), .n_w(n_hw), .n_r(n_hr));
    m4_slice #(.ROWS(ROWS), .BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .XA_W(XA_W), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .PART_LG(PART_LG), .HM_W(HA_W + 1)) dut (
        .clk, .rst_n(st_n), .cfg_stage, .cfg_ring(cfg_ring[HA_W:0]), .cfg_s32, .cfg_grps, .cfg_units, .cfg_pad, .cfg_pages,
        .pt_valid(ptv), .pt_ready(ptr), .pt_kind(ptk), .pt_layer(2'(an_l)), .pt_page(ptp), .pt_slot(pts),
        .tk_valid(tkv), .tk_ready(tkr), .tk_slot(tks), .tk_tag(tkg), .tk_tok(cfg_tok), .tk_x(tkx), .tk_last(1'b1), .nx_valid(nxv), .nx_slot(nxs),
        .rj_valid(1'b0), .rj_ready(), .rj_tag('0), .rj_kind(1'b0), .rj_layer('0), .rj_addr('0), .rj_tok('0), .rj_x('0),
        .x_we(x_v), .x_row({4{x_row}}), .x_addr({4{x_addr[XA_W-1:2]}}), .x_data({4{x_data}}),
        .ar_valid(rav), .ar_ready(rar), .ar_id(rai), .ar_addr(raa), .ar_len(ral), .ar_user(rau),
        .r_valid(rrv), .r_ready(rrr), .r_id(ri), .r_data(rd), .r_user(ru),
        .hw_valid(hwv), .hw_ready(hwr), .hw_addr(hwa), .hw_data(hwd), .hr_valid(hrv), .hr_ready(hrr), .hr_addr(hra),
        .hd_valid(hdv), .hd_data(hdd),
        .y_room(2'b11), .yg_valid(), .yg_tok(),
        .y_valid(yv), .y_tag(ytag), .y_grp(ygrp), .y_row(yrow), .y_data(yd), .ev_fatal(evf), .ev_refresh(evr), .ev_part(), .ev_tile(evt));
    assign x_v = {3'd0, x_we} << x_addr[1:0];
    /* verilator lint_off SYNCASYNCNET */
    a_tokens: assert property (@(posedge clk) disable iff (!st_n) tkv |-> tkr);     // a slot takes the tokens of its part at once
    /* verilator lint_on SYNCASYNCNET */

    int     slot_l [1 << PART_LG], slot_e [1 << PART_LG];
    bit     slot_k [1 << PART_LG], slot_open [1 << PART_LG];
    int     lot_l [4 << PART_LG], lot_e [4 << PART_LG], n_lot;      // layer and expert of a lot
    bit     lot_k [4 << PART_LG];
    longint t_now, gu_t [256], d_t [256][64];           // when a part may start: gate+up of a layer, down of an expert
    int     left_l [256], left_e [256][64];             // results still missing
    int     fd, hit;
    string  fn;
    initial begin
        if (!$value$plusargs("y=%s", fn)) fn = "y.hex";
        fd = $fopen(fn, "w");
    end
    always_ff @(posedge clk or negedge st_n)
        if (!st_n) begin
            t_now = 0; n_lot = 0; tkv <= 1'b0; n_y <= 0; done <= 1'b0;
            for (int l = 0; l < 256; l++) begin
                gu_t[l] = -1;
                left_l[l] = -1;
                for (int e = 0; e < 64; e++) begin d_t[l][e] = -1; left_e[l][e] = -1; end
            end
            for (int i = 0; i < (1 << PART_LG); i++) slot_open[i] = 0;
        end else begin
            t_now++;
            if (go && gu_t[0] < 0) gu_t[0] = t_now + longint'(cfg_first);
            if (ptv && ptr) begin
                slot_l[pts] = an_l; slot_e[pts] = an_e; slot_k[pts] = ptk; slot_open[pts] = 1;
            end
            // results: count them, decide what may start next
            for (int t = 0; t < 2; t++) if (yv[t]) begin
                automatic int l = lot_l[ytag[t][PART_LG+1:0]], e = lot_e[ytag[t][PART_LG+1:0]];
                automatic bit k = lot_k[ytag[t][PART_LG+1:0]];
                $fdisplay(fd, "%0d %0d %0d %0d %0d %0464h", l, e, k, ygrp[t], yrow[t], yd[t]);
                if (left_l[l] < 0) left_l[l] = int'(cfg_experts) * int'(cfg_tok) * (int'(cfg_grps[0]) + int'(cfg_grps[1]));
                if (left_e[l][e] < 0) left_e[l][e] = int'(cfg_tok) * int'(cfg_grps[0]);
                left_l[l]--;
                if (!k) begin
                    left_e[l][e]--;
                    if (left_e[l][e] == 0) d_t[l][e] = t_now + longint'(cfg_gather);
                end
                if (left_l[l] == 0) begin
                    gu_t[l+1] = t_now + longint'(cfg_att);
                    if (l == int'(cfg_layers) - 1) begin
                        $fflush(fd);
                        done <= 1'b1;
                    end
                end
            end
            n_y <= n_y + 32'($countones(yv));
            // one "tokens are there" message per cycle
            hit = -1;
            for (int i = (1 << PART_LG) - 1; i >= 0; i--)
                if (slot_open[i]) begin
                    automatic longint t = slot_k[i] ? d_t[slot_l[i]][slot_e[i]] : gu_t[slot_l[i]];
                    if (t >= 0 && t_now >= t) hit = i;
                end
            tkv <= hit >= 0;
            if (hit >= 0) begin
                tks <= PART_LG'(hit);
                tkg <= (PART_LG+2)'(n_lot);
                lot_l[n_lot] = slot_l[hit]; lot_e[n_lot] = slot_e[hit]; lot_k[n_lot] = slot_k[hit];
                n_lot = (n_lot + 1) % (4 << PART_LG);
                tkx <= XA_W'(slot_k[hit] ? int'(cfg_units[0]) * (cfg_s32 ? 16 : 8) : 0);
                slot_open[hit] = 0;
            end
        end
    final $fclose(fd);
`else
    // ------------------------------------------------------------ the four lanes alone, every beat compared with the image
    logic [3:0]         rdy, wv4, mis;
    logic [3:0][511:0]  wd4;
    logic               take, pt_go;
    int                 credit, n_part, n_out;          // bytes the sink may take; parts announced, parts delivered
    assign ptr   = &rdy && n_part - n_out < 64;
    assign pt_go = ptv && ptr;
    assign take  = (&wv4) && (cfg_use == '0 || credit >= 256);      // the four lanes move in lockstep, as in the slice
    logic [21:0]        q_page [64];                    // parts under way: first page, number of pages
    logic [15:0]        q_n    [64];
    logic [15:0]        o_pg;
    logic [5:0]         o_bt;
    always_ff @(posedge clk or negedge st_n)
        if (!st_n) begin
            n_part = 0; n_out = 0; credit <= 0; o_pg <= '0; o_bt <= '0; n_wrong <= '0; done <= 1'b0;
        end else begin
            credit <= (credit > 1024 ? 1024 : credit) + int'(cfg_use) - (take ? 256 : 0);
            if (pt_go) begin
                q_page[n_part % 64] = ptp;
                q_n[n_part % 64]    = cfg_pages[ptk];
                n_part++;
            end
            if (take) begin
                n_wrong <= n_wrong + 32'($countones(mis));
                for (int p = 0; p < 4; p++)
                    if (mis[p] && n_wrong < 8)
                        $display("tb_client: wrong data, page %h beat %0d", {q_page[n_out % 64] + 22'(o_pg), 2'(p)}, o_bt);
                o_bt    <= o_bt + 1'b1;
                if (&o_bt) begin
                    o_pg <= o_pg + 1'b1;
                    if (o_pg + 1'b1 == q_n[n_out % 64]) begin
                        o_pg <= '0;
                        n_out++;
                    end
                end
            end
            done <= n_part != 0 && n_part == n_out && an_l >= int'(cfg_layers);
        end
    assign n_y  = n_out;
    assign n_hw = '0;
    assign n_hr = '0;
    for (genvar p = 0; p < 4; p++) begin : lane
        logic                bwe, bre;
        logic [SLOT_LG+5:0]  bwa, bra;
        logic [511:0]        bwd, brd;
        // the image is that of the copy engine: what it has written last
        assign mis[p] = wd4[p] != u_copy.mem[HM_LG'(MEM_LG'({22'(q_page[n_out % 64] + 22'(o_pg)), 2'(p), o_bt}))];
        hbf_rd_lane #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG)) u_rd (
            .clk, .rst_n(st_n), .lane_id(2'(p)), .cfg_burst(1'b1), .cmd_valid(pt_go), .cmd_ready(rdy[p]),
            .cmd_page(ptp), .cmd_groups(cfg_pages[ptk]), .cmd_grp_pages((SLOT_LG+1)'(1)), .cmd_replay(8'd1),
            .ar_valid(rav[p]), .ar_ready(rar[p]), .ar_id(rai[p]), .ar_addr(raa[p]), .ar_len(ral[p]), .ar_user(rau[p]),
            .r_valid(rrv[p]), .r_ready(rrr[p]), .r_id(ri[p]), .r_data(rd[p]), .r_user(ru[p]),
            .buf_we(bwe), .buf_waddr(bwa), .buf_wdata(bwd), .buf_re(bre), .buf_raddr(bra), .buf_rdata(brd),
            .w_valid(wv4[p]), .w_ready(take), .w_data(wd4[p]),
            .ev_fatal(evf[p]), .ev_refresh(evr[p]), .ev_code(evc[p]), .ev_page(evp[p]));
        ram_1r1w #(.AW(SLOT_LG+6), .DW(512)) u_buf (
            .clk, .we(bwe), .waddr(bwa), .wdata(bwd), .re(bre), .raddr(bra), .rdata(brd));
    end
`endif
endmodule
`default_nettype wire
