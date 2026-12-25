// MiniMax M4 experts streamed layer after layer through one channel.
//
// The bench plays the rest of the NPU: it announces the parts of every layer in
// flash order (GU0, GU1, D0, GU2, D1, ...) and says when their tokens are there:
//   gate+up of layer L : cfg_att cycles after the last result of layer L-1 (layer 0: cfg_first after go)
//   down of expert e   : cfg_gather cycles after the last gate+up result of e
// Every cfg_hot-th expert has cfg_lots lots of tokens, its down part follows lot by lot;
// every cfg_nil-th one is wanted by nobody. Lots take turns between two sets of activations.
// A further lot comes cfg_pause cycles after the slot has asked for it.
// The last cfg_res experts of a layer stay in HBM, behind the ring: they are never announced,
// their parts come as jobs once their tokens are there.
// Results go to a file, cycle counts per microsecond to another one.
`default_nettype none
module tb_m4 #(parameter int ROWS = 4, parameter int BANK_LG = 5, parameter int SLOT_LG = 6, parameter int MEM_LG = 17,
               parameter int XA_W = 11, parameter int HA_W = 15, parameter int FIFO_LG = 9, parameter int PART_LG = 7, parameter int HM_W = HA_W < 10 ? 11 : HA_W + 1) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         cfg_stage,
    input  wire  [31:0] cfg_ring,                       // 256-byte words, at most 2**HA_W
    input  wire         cfg_s32,
    input  wire  [1:0][5:0]  cfg_grps,
    input  wire  [1:0][6:0]  cfg_units,
    input  wire  [1:0][5:0]  cfg_pad,
    input  wire  [1:0][15:0] cfg_pages,
    input  wire  [15:0] cfg_tr, cfg_tr_blk, cfg_tr_wl, cfg_lat,
    input  wire  [9:0]  cfg_rate, cfg_hrate, cfg_hlat, cfg_hstop, cfg_retry_pm,
    input  wire  [7:0]  cfg_layers, cfg_experts,        // what one run streams
    input  wire  [31:0] cfg_first, cfg_att, cfg_gather, cfg_pause,
    input  wire  [21:0] cfg_pitch,                      // lane pages from one expert to the next
    input  wire         cfg_seq,                        // 1: the parts lie in flash in the order in which they are read
    input  wire  [6:0]  cfg_tok,
    input  wire  [7:0]  cfg_hot, cfg_nil,               // 0: none
    input  wire  [2:0]  cfg_lots,
    input  wire  [7:0]  cfg_res,
    input  wire  [31:0] cfg_words,                      // HBM words of an expert, gate+up first
    input  wire  [31:0] cfg_down,                       // words of its gate+up part
    input  wire         go,
    input  wire         x_we,
    input  wire  [$clog2(ROWS)-1:0] x_row,
    input  wire  [XA_W-1:0] x_addr,
    input  wire  [71:0] x_data,
    output logic [31:0] n_y, n_hbf, n_hw, n_hr, n_tile, cycles, t_first, t_last,
    output logic [7:0]  viol,
    output logic [3:0]  ev_fatal,
    output logic        done
);
    logic [3:0] arv, arr, rv, rr, evr;
    logic [3:0][13:0] ari, rid;
    logic [3:0][35:0] ara;
    logic [3:0][7:0]  arl;
    logic [3:0][8:0]  aru, ru;
    logic [3:0][511:0] rd;
    logic hwv, hwr, hrv, hrr, hdv, ptv, ptr, ptk, tkv, tkr, tkl, nxv, rjv, rjr;
    logic [6:0] tkn;
    logic [1:0] yv, evt;
    logic [HM_W-1:0] hwa, hra;
    logic [2047:0] hwd, hdd;
    logic [21:0] ptp;
    logic [PART_LG-1:0] pts, tks, nxs;
    logic [PART_LG+1:0] tkg;                            // {lot modulo 4, slot}
    logic [3:0]         x_v;
    logic [XA_W-1:0] tkx;
    logic [1:0][PART_LG+2:0] ytag;
    logic [1:0][5:0] ygrp;
    logic [1:0][6:0] yrow;
    logic [1:0][3:0][7:0][57:0] yd;

    hbf_ch_model #(.BANK_LG(BANK_LG+2), .MEM_LG(MEM_LG)) u_hbf (
        .clk, .rst_n, .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_lat, .cfg_rate, .cfg_shuffle(1'b1), .cfg_retry_pm, .cfg_cecc_pm(10'd0),
        .cfg_stall_pm(10'd0), .cfg_bad_page(24'hFFFFFF), .cfg_use_mem(1'b1),
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arl), .ar_user(aru),
        .r_valid(rv), .r_ready(rr), .r_id(rid), .r_data(rd), .r_user(ru), .viol, .senses(), .opens(), .sense_ns());

    hbm_model #(.A_W(HM_W)) u_hbm (
        .clk, .rst_n, .cfg_rate(cfg_hrate), .cfg_lat(cfg_hlat), .cfg_stop_pm(cfg_hstop), .w_valid(hwv), .w_ready(hwr), .w_addr(hwa), .w_data(hwd),
        .r_valid(hrv), .r_ready(hrr), .r_addr(hra), .d_valid(hdv), .d_data(hdd), .n_w(n_hw), .n_r(n_hr));

    m4_slice #(.ROWS(ROWS), .BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .XA_W(XA_W), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .PART_LG(PART_LG), .HM_W(HM_W)) dut (
        .clk, .rst_n, .cfg_stage, .cfg_ring(cfg_ring[HA_W:0]), .cfg_s32, .cfg_grps, .cfg_units, .cfg_pad, .cfg_pages,
        .pt_valid(ptv), .pt_ready(ptr), .pt_kind(ptk), .pt_layer(2'(an_l)), .pt_page(ptp), .pt_slot(pts),
        .tk_valid(tkv), .tk_ready(tkr), .tk_slot(tks), .tk_tag(tkg), .tk_tok(tkn), .tk_x(tkx), .tk_last(tkl), .nx_valid(nxv), .nx_slot(nxs),
        .rj_valid(rjv), .rj_ready(rjr), .rj_tag(rj.tag), .rj_kind(rj.k), .rj_layer(2'(rj.l)), .rj_addr(rj.addr), .rj_tok(cfg_tok), .rj_x(rj.x),
        .x_we(x_v), .x_row({4{x_row}}), .x_addr({4{x_addr[XA_W-1:2]}}), .x_data({4{x_data}}),
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arl), .ar_user(aru),
        .r_valid(rv), .r_ready(rr), .r_id(rid), .r_data(rd), .r_user(ru),
        .hw_valid(hwv), .hw_ready(hwr), .hw_addr(hwa), .hw_data(hwd), .hr_valid(hrv), .hr_ready(hrr), .hr_addr(hra),
        .hd_valid(hdv), .hd_data(hdd),
        .y_room(2'b11), .yg_valid(), .yg_tok(),
        .y_valid(yv), .y_tag(ytag), .y_grp(ygrp), .y_row(yrow), .y_data(yd), .ev_fatal, .ev_refresh(evr), .ev_part(), .ev_tile(evt));
    assign x_v = {3'd0, x_we} << x_addr[1:0];
    /* verilator lint_off SYNCASYNCNET */
    a_next: assert property (@(posedge clk) disable iff (!rst_n) tkv |-> tkr);      // nx_valid came before
    /* verilator lint_on SYNCASYNCNET */

    // ------------------------------------------------ announce parts in flash order
    // step 0: GU0, then GU1 D0 GU2 D1 ... and D(n-1) at the end
    int      an_l, an_s;                                // layer, step 0..2n-1
    int      n_f;                                       // experts of a layer that come from flash
    assign   n_f = int'(cfg_experts) - int'(cfg_res);
    int      an_e;
    localparam int NE = 128;                            // most experts of a layer
    int      slot_l [1 << PART_LG], slot_e [1 << PART_LG];
    bit      slot_k [1 << PART_LG], slot_open [1 << PART_LG];
    int      slot_j [1 << PART_LG];                     // the lot that is due
    longint  slot_t [1 << PART_LG];                     // it comes no earlier than this
    int      slot_rest [1 << PART_LG];                  // results of the part in this slot that are still to come
    // lots of an expert: 0 if nobody wants it. The two kinds never meet in one expert.
    function automatic int lots(input int e);
        if (cfg_nil != '0 && e % int'(cfg_nil) == int'(cfg_nil) - 1) return 0;
        return cfg_hot != '0 && e % int'(cfg_hot) == 0 ? int'(cfg_lots) : 1;
    endfunction
    always_comb begin
        an_e = 0; ptk = 1'b0;
        if (an_s == 0)                              begin ptk = 1'b0; an_e = 0; end
        else if (an_s == 2*n_f - 1)                 begin ptk = 1'b1; an_e = n_f - 1; end
        else if (an_s % 2 == 1)                     begin ptk = 1'b0; an_e = (an_s + 1) / 2; end
        else                                        begin ptk = 1'b1; an_e = an_s / 2 - 1; end
        // Either every expert is one piece, gate+up in front of down, or down of expert e lies behind gate+up of expert e+1: then the
        // addresses of a layer rise without a jump and no plane ever gets more pages than its neighbours.
        if (!cfg_seq)       ptp = 22'((an_l * int'(cfg_experts) + an_e) * int'(cfg_pitch)) + (ptk ? 22'(cfg_pages[0]) : 22'd0);
        else if (an_s == 0) ptp = 22'(an_l * int'(cfg_experts) * int'(cfg_pitch));
        else                ptp = 22'((an_l * int'(cfg_experts) + (an_s - 1) / 2) * int'(cfg_pitch)) + 22'(cfg_pages[0])
                                  + (ptk && an_s != 2*n_f - 1 ? 22'(cfg_pages[0]) : 22'd0);
        // results are named by their slot alone, so a slot is used again only when the last result of its old part is here (rule of weight_stage)
        ptv = go && an_l < int'(cfg_layers) && slot_rest[pts] == 0;
    end
    // ---------------------------------------------------------------- token arrival
    longint  now;
    longint  gu_t [256];                                // when the gate+up part of layer L may start
    longint  d_t [256][NE][8];                          // when the down part may start, per lot
    int      left_l [256];                              // results still missing in a layer
    int      left_e [256][NE][8];                       // gate+up results still missing, per lot
    int      lots_l;                                    // lots of one layer
    int      fd, ft, us, hit;
    int      c_hbf, c_hw, c_hr, c_tile, q_hw, q_hr;
    string   fn;
    // ------------------------------------------------ jobs for the experts in HBM
    typedef struct packed {
        logic [PART_LG+1:0] tag;
        logic [7:0]         l, e;
        logic               k;
        logic [2:0]         j;
        logic [HM_W-1:0]    addr;
        logic [XA_W-1:0]    x;
    } job_t;
    job_t    rj;
    job_t    sent [1 << (PART_LG+2)];                   // what a tag stands for
    int      rl, rg;                                    // layer in work, its next gate+up job (expert, lot)
    bit      d_sent [NE][8];                            // down jobs given out in this layer
    // expert and lot of the next job: a down part that may start, else the next gate+up part
    function automatic void next_job();
        automatic int xw = (int'(cfg_units[0]) + int'(cfg_units[1])) * (cfg_s32 ? 16 : 8);
        automatic int e = -1, j = 0, k = 0, open = 0;
        automatic job_t n;
        for (int q = int'(cfg_experts) - 1; q >= n_f; q--)
            for (int o = lots(q) - 1; o >= 0; o--)
                if (!d_sent[q][o]) begin
                    open = 1;
                    if (d_t[rl][q][o] >= 0 && now >= d_t[rl][q][o]) begin e = q; j = o; k = 1; end
                end
        if (e < 0 && rg < 8*int'(cfg_res)) begin
            while (rg < 8*int'(cfg_res) && rg % 8 >= lots(n_f + rg / 8)) rg++;
            if (rg < 8*int'(cfg_res)) begin e = n_f + rg / 8; j = rg % 8; open = 1; rg++; end
        end
        if (open == 0) begin                            // the layer is done, on to the next one
            rl++; rg = 0;
            for (int q = 0; q < NE; q++) for (int o = 0; o < 8; o++) d_sent[q][o] = 0;
        end
        if (e >= 0) begin
            if (k == 1) d_sent[e][j] = 1;
            n.tag  = rj.tag + 1'b1;
            n.l    = 8'(rl);
            n.e    = 8'(e);
            n.k    = 1'(k);
            n.j    = 3'(j);
            n.x    = XA_W'((k == 1 ? int'(cfg_units[0]) * (cfg_s32 ? 16 : 8) : 0) + (j % 2) * xw);
            n.addr = HM_W'((1 << HA_W) + (rl * int'(cfg_experts) + e) % 2 * int'(cfg_words) + k * int'(cfg_down));
            sent[n.tag] = n;                            // the first results may come before the job is taken
            rj     <= n;
            rjv    <= 1'b1;
        end
    endfunction
    initial begin
        if (!$value$plusargs("y=%s", fn)) fn = "y.hex";
        fd = $fopen(fn, "w");
        ft = $fopen({fn, ".trace"}, "w");
        if ($value$plusargs("res=%s", fn)) $readmemh(fn, u_hbm.mem, 1 << HA_W);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            an_l <= 0; an_s <= 0; now = 0; tkv <= 1'b0;
            n_y <= 0; n_hbf <= 0; n_tile <= 0; cycles <= 0; t_first <= 0; t_last <= 0; done <= 1'b0;
            c_hbf = 0; c_tile = 0; q_hw = 0; q_hr = 0; us = 0;
            lots_l = 0;
            for (int e = 0; e < int'(cfg_experts); e++) lots_l += lots(e);
            for (int l = 0; l < 256; l++) begin
                gu_t[l] = -1;
                left_l[l] = -1;
                for (int e = 0; e < NE; e++) for (int j = 0; j < 8; j++) begin d_t[l][e][j] = -1; left_e[l][e][j] = -1; end
            end
            for (int i = 0; i < (1 << PART_LG); i++) begin slot_open[i] = 0; slot_j[i] = 0; slot_rest[i] = 0; end
            rjv <= 1'b0; rj <= '0; rl = 0; rg = 0;
            for (int q = 0; q < NE; q++) for (int o = 0; o < 8; o++) d_sent[q][o] = 0;
        end else begin
            now++;
            cycles <= cycles + 1;
            if (go && gu_t[0] < 0) gu_t[0] = now + longint'(cfg_first);
            if (ptv && ptr) begin
                slot_l[pts] = an_l; slot_e[pts] = an_e; slot_k[pts] = ptk; slot_open[pts] = 1; slot_j[pts] = 0; slot_t[pts] = 0;
                slot_rest[pts] = lots(an_e) * int'(cfg_tok) * int'(cfg_grps[ptk]);
                if (an_s == 2*n_f - 1) begin an_s <= 0; an_l <= an_l + 1; end
                else an_s <= an_s + 1;
            end
            // results: count them, decide what may start next
            for (int t = 0; t < 2; t++) if (yv[t]) begin
                automatic bit   r = ytag[t][PART_LG+2];
                automatic job_t s = sent[ytag[t][PART_LG+1:0]];
                automatic int l = r ? int'(s.l) : slot_l[ytag[t][PART_LG-1:0]], e = r ? int'(s.e) : slot_e[ytag[t][PART_LG-1:0]];
                automatic bit k = r ? s.k : slot_k[ytag[t][PART_LG-1:0]];
                automatic int j = r ? int'(s.j) : int'(ytag[t][PART_LG+:2]);        // at most four lots
                $fdisplay(fd, "%0d %0d %0d %0d %0d %0d %0464h", l, e, k, j, ygrp[t], yrow[t], yd[t]);
                if (left_l[l] < 0) left_l[l] = lots_l * int'(cfg_tok) * (int'(cfg_grps[0]) + int'(cfg_grps[1]));
                if (left_e[l][e][j] < 0) left_e[l][e][j] = int'(cfg_tok) * int'(cfg_grps[0]);
                left_l[l]--;
                if (!r) slot_rest[ytag[t][PART_LG-1:0]]--;
                if (!k) begin
                    left_e[l][e][j]--;
                    if (left_e[l][e][j] == 0) d_t[l][e][j] = now + longint'(cfg_gather);
                end
                if (left_l[l] == 0) begin
                    gu_t[l+1] = now + longint'(cfg_att);
                    if (l == int'(cfg_layers) - 1) begin
                        $fflush(fd);
                        done <= 1'b1;
                    end
                end
            end
            n_y <= n_y + 32'($countones(yv));
            // one "tokens are there" message per cycle; an expert that nobody wants is known with the layer
            if (nxv) begin
                assert (!slot_open[nxs] && slot_j[nxs] < lots(slot_e[nxs])) else $error("slot %0d opened without a further lot", nxs);
                slot_open[nxs] = 1;
                slot_t[nxs] = now + longint'(cfg_pause);
            end
            hit = -1;
            for (int i = (1 << PART_LG) - 1; i >= 0; i--)
                if (slot_open[i]) begin
                    automatic longint t = slot_k[i] && lots(slot_e[i]) != 0 ? d_t[slot_l[i]][slot_e[i]][slot_j[i]] : gu_t[slot_l[i]];
                    if (t >= 0 && now >= t && now >= slot_t[i]) hit = i;
                end
            tkv <= hit >= 0;
            if (hit >= 0) begin
                automatic int xw = (int'(cfg_units[0]) + int'(cfg_units[1])) * (cfg_s32 ? 16 : 8);     // activations of one lot
                tks <= PART_LG'(hit);
                tkg <= {2'(slot_j[hit]), PART_LG'(hit)};
                tkn <= lots(slot_e[hit]) == 0 ? '0 : cfg_tok;
                tkl <= slot_j[hit] >= lots(slot_e[hit]) - 1;
                tkx <= XA_W'((slot_k[hit] ? int'(cfg_units[0]) * (cfg_s32 ? 16 : 8) : 0) + (slot_j[hit] % 2) * xw);
                slot_open[hit] = 0;
                slot_j[hit]++;
            end
            // jobs for the experts in HBM, one after the other
            if (rjv && rjr) rjv <= 1'b0;
            if (cfg_res != '0 && rl < int'(cfg_layers) && gu_t[rl] >= 0 && now >= gu_t[rl] && !rjv) next_job();
            // traffic
            c_hbf += $countones(rv & rr);
            c_tile += $countones(evt);
            n_hbf  <= n_hbf + $countones(rv & rr);
            n_tile <= n_tile + 32'($countones(evt));
            if (|(rv & rr)) begin
                if (t_first == 0) t_first <= cycles;
                t_last <= cycles;
            end
            if (now % 1000 == 0) begin                  // bytes per ns = GB/s
                $fdisplay(ft, "%0d %0d %0d %0d %0d", us, c_hbf*64/1000, (int'(n_hw)-q_hw)*256/1000, (int'(n_hr)-q_hr)*256/1000, c_tile*256/1000);
                $fflush(ft);
                us++; c_hbf = 0; c_tile = 0; q_hw = int'(n_hw); q_hr = int'(n_hr);
            end
        end
    final begin $fclose(fd); $fclose(ft); end
endmodule
`default_nettype wire
