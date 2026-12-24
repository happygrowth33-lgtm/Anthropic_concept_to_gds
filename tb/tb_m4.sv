// MiniMax M4 experts streamed layer after layer through one channel.
//
// The bench plays the rest of the NPU: it announces the parts of every layer in
// flash order (GU0, GU1, D0, GU2, D1, ...) and says when their tokens are there:
//   gate+up of layer L : cfg_att cycles after the last result of layer L-1 (layer 0: cfg_first after go)
//   down of expert e   : cfg_gather cycles after the last gate+up result of e
// Results go to a file, cycle counts per microsecond to another one.
`default_nettype none
module tb_m4 #(parameter int ROWS = 4, parameter int BANK_LG = 5, parameter int SLOT_LG = 6, parameter int MEM_LG = 17,
               parameter int XA_W = 11, parameter int HA_W = 15, parameter int FIFO_LG = 9, parameter int PART_LG = 6) (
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
    input  wire  [9:0]  cfg_rate, cfg_hrate, cfg_hlat, cfg_retry_pm,
    input  wire  [7:0]  cfg_layers, cfg_experts,        // what one run streams
    input  wire  [31:0] cfg_first, cfg_att, cfg_gather,
    input  wire  [21:0] cfg_pitch,                      // lane pages from one expert to the next
    input  wire  [6:0]  cfg_tok,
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
    logic hwv, hwr, hrv, hrr, hdv, ptv, ptr, ptk, tkv;
    logic [1:0] yv, evt;
    logic [HA_W-1:0] hwa, hra;
    logic [2047:0] hwd, hdd;
    logic [21:0] ptp;
    logic [PART_LG-1:0] pts, tks;
    logic [XA_W-1:0] tkx;
    logic [1:0][7:0] ytag;
    logic [1:0][5:0] ygrp;
    logic [1:0][6:0] yrow;
    logic [1:0][3:0][7:0][57:0] yd;

    hbf_ch_model #(.BANK_LG(BANK_LG+2), .MEM_LG(MEM_LG)) u_hbf (
        .clk, .rst_n, .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_lat, .cfg_rate, .cfg_shuffle(1'b1), .cfg_retry_pm, .cfg_cecc_pm(10'd0),
        .cfg_stall_pm(10'd0), .cfg_bad_page(24'hFFFFFF), .cfg_use_mem(1'b1),
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arl), .ar_user(aru),
        .r_valid(rv), .r_ready(rr), .r_id(rid), .r_data(rd), .r_user(ru), .viol, .senses(), .opens(), .sense_ns());

    hbm_model #(.A_W(HA_W)) u_hbm (
        .clk, .rst_n, .cfg_rate(cfg_hrate), .cfg_lat(cfg_hlat), .w_valid(hwv), .w_ready(hwr), .w_addr(hwa), .w_data(hwd),
        .r_valid(hrv), .r_ready(hrr), .r_addr(hra), .d_valid(hdv), .d_data(hdd), .n_w(n_hw), .n_r(n_hr));

    m4_slice #(.ROWS(ROWS), .BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .XA_W(XA_W), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .PART_LG(PART_LG)) dut (
        .clk, .rst_n, .cfg_stage, .cfg_ring(cfg_ring[HA_W:0]), .cfg_s32, .cfg_grps, .cfg_units, .cfg_pad, .cfg_pages,
        .pt_valid(ptv), .pt_ready(ptr), .pt_kind(ptk), .pt_layer(2'(an_l)), .pt_page(ptp), .pt_slot(pts),
        .tk_valid(tkv), .tk_slot(tks), .tk_tok(cfg_tok), .tk_x(tkx), .x_we, .x_row, .x_addr, .x_data,
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arl), .ar_user(aru),
        .r_valid(rv), .r_ready(rr), .r_id(rid), .r_data(rd), .r_user(ru),
        .hw_valid(hwv), .hw_ready(hwr), .hw_addr(hwa), .hw_data(hwd), .hr_valid(hrv), .hr_ready(hrr), .hr_addr(hra),
        .hd_valid(hdv), .hd_data(hdd),
        .y_valid(yv), .y_tag(ytag), .y_grp(ygrp), .y_row(yrow), .y_data(yd), .ev_fatal, .ev_refresh(evr), .ev_tile(evt));

    // ------------------------------------------------ announce parts in flash order
    // step 0: GU0, then GU1 D0 GU2 D1 ... and D(n-1) at the end
    int      an_l, an_s;                                // layer, step 0..2n-1
    int      an_e;
    int      slot_l [1 << PART_LG], slot_e [1 << PART_LG];
    bit      slot_k [1 << PART_LG], slot_open [1 << PART_LG];
    always_comb begin
        an_e = 0; ptk = 1'b0;
        if (an_s == 0)                              begin ptk = 1'b0; an_e = 0; end
        else if (an_s == 2*int'(cfg_experts) - 1)   begin ptk = 1'b1; an_e = int'(cfg_experts) - 1; end
        else if (an_s % 2 == 1)                     begin ptk = 1'b0; an_e = (an_s + 1) / 2; end
        else                                        begin ptk = 1'b1; an_e = an_s / 2 - 1; end
        ptp = 22'((an_l * int'(cfg_experts) + an_e) * int'(cfg_pitch)) + (ptk ? 22'(cfg_pages[0]) : 22'd0);
        ptv = go && an_l < int'(cfg_layers);
    end
    // ---------------------------------------------------------------- token arrival
    longint  now;
    longint  gu_t [256];                                // when the gate+up part of layer L may start
    longint  d_t [256][64];                             // when the down part of an expert may start
    int      left_l [256];                              // results still missing in a layer
    int      left_e [256][64];                          // gate+up results still missing
    int      fd, ft, us, hit;
    int      c_hbf, c_hw, c_hr, c_tile, q_hw, q_hr;
    string   fn;
    initial begin
        if (!$value$plusargs("y=%s", fn)) fn = "y.hex";
        fd = $fopen(fn, "w");
        ft = $fopen({fn, ".trace"}, "w");
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            an_l <= 0; an_s <= 0; now = 0; tkv <= 1'b0;
            n_y <= 0; n_hbf <= 0; n_tile <= 0; cycles <= 0; t_first <= 0; t_last <= 0; done <= 1'b0;
            c_hbf = 0; c_tile = 0; q_hw = 0; q_hr = 0; us = 0;
            for (int l = 0; l < 256; l++) begin
                gu_t[l] = -1;
                left_l[l] = -1;
                for (int e = 0; e < 64; e++) begin d_t[l][e] = -1; left_e[l][e] = -1; end
            end
            for (int i = 0; i < (1 << PART_LG); i++) slot_open[i] = 0;
        end else begin
            now++;
            cycles <= cycles + 1;
            if (go && gu_t[0] < 0) gu_t[0] = now + longint'(cfg_first);
            if (ptv && ptr) begin
                slot_l[pts] = an_l; slot_e[pts] = an_e; slot_k[pts] = ptk; slot_open[pts] = 1;
                if (an_s == 2*int'(cfg_experts) - 1) begin an_s <= 0; an_l <= an_l + 1; end
                else an_s <= an_s + 1;
            end
            // results: count them, decide what may start next
            for (int t = 0; t < 2; t++) if (yv[t]) begin
                automatic int l = slot_l[ytag[t][PART_LG-1:0]], e = slot_e[ytag[t][PART_LG-1:0]];
                automatic bit k = slot_k[ytag[t][PART_LG-1:0]];
                $fdisplay(fd, "%0d %0d %0d %0d %0d %0464h", l, e, k, ygrp[t], yrow[t], yd[t]);
                if (left_l[l] < 0) left_l[l] = int'(cfg_experts) * int'(cfg_tok) * (int'(cfg_grps[0]) + int'(cfg_grps[1]));
                if (left_e[l][e] < 0) left_e[l][e] = int'(cfg_tok) * int'(cfg_grps[0]);
                left_l[l]--;
                if (!k) begin
                    left_e[l][e]--;
                    if (left_e[l][e] == 0) d_t[l][e] = now + longint'(cfg_gather);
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
            // one "tokens are there" message per cycle
            hit = -1;
            for (int i = (1 << PART_LG) - 1; i >= 0; i--)
                if (slot_open[i]) begin
                    automatic longint t = slot_k[i] ? d_t[slot_l[i]][slot_e[i]] : gu_t[slot_l[i]];
                    if (t >= 0 && now >= t) hit = i;
                end
            tkv <= hit >= 0;
            if (hit >= 0) begin
                tks <= PART_LG'(hit);
                tkx <= slot_k[hit] ? XA_W'(cfg_units[0]) << (cfg_s32 ? 4 : 3) : '0;
                slot_open[hit] = 0;
            end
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
