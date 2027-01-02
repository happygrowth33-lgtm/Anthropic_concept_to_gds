// hbm4_slice: controller, PHY and eight HBM4 pseudo-channels in the place of tb/hbm_model.sv.
//
// Same ports, same order rule (a write counts before a read of the same cycle). The bandwidth
// follows from the pin rate, the timing rules and the controller, so cfg_rate and cfg_lat have no
// effect. With +k_load=<words per 1024 cycles> port K reads 4 KiB blocks above the ring at the same
// time, as attention would, random ones or with +k_seq=1 one after the other; every word of them is
// compared with the initial contents of the device model.
//
// Any broken timing rule, clash on shared pins or wrong word stops the simulation. At the end the
// totals since the last reset go to +slice=<file> as one JSON line. +k_share, +w_hi, +w_len, +r_len
// and +ref_max try other settings of the controller. With fewer than eight pseudo-channels the timing
// is the same and the upper part of each word is missing: enough for benches that look at the lower one.
`default_nettype none
module hbm4_slice
    import hbm_pkg::*, hbm4_pkg::*, hbm4_cfg_pkg::*;
#(
    parameter int A_W     = 15,             // ring of 2**A_W words of 256 bytes, from address 0
    parameter int RATE    = 9375,           // Mb/s per pin
    parameter int PRESET  = 0,              // 0 slow, 1 ccdl4, 2 fast
    parameter int WB_LG   = 7,
    parameter int N_PC    = 8
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire  [9:0]        cfg_rate,
    input  wire  [9:0]        cfg_lat,
    input  wire               w_valid,
    output logic              w_ready,
    input  wire  [A_W-1:0]    w_addr,
    input  wire  [2047:0]     w_data,
    input  wire               r_valid,
    output logic              r_ready,
    input  wire  [A_W-1:0]    r_addr,
    output logic              d_valid,
    output logic [2047:0]     d_data,
    output logic [31:0]       n_w, n_r
);
    localparam int DW = 256 * N_PC, C_AW = 25, TAG_W = 5, PH = 4;
    localparam int BLOCKS = 1 << 18;        // port K reads 1 GiB above the ring
    localparam int K_BASE = (1 << A_W) / 16;

    hbm_cfg_t                       cfg;
    int                             k_load, k_seq, rate, preset;
    initial begin
        int v;
        rate   = run_rate(RATE);            // +pin_rate and +preset go first, for the models too
        preset = run_preset(PRESET);
        cfg    = hbm4_ctl(rate, preset);
        k_load = 0;                         // 1024: as fast as possible
        k_seq  = 0;
        void'($value$plusargs("k_load=%d", k_load));
        void'($value$plusargs("k_seq=%d", k_seq));
        if ($value$plusargs("k_share=%d", v)) cfg.k_share = 8'(v);
        if ($value$plusargs("w_hi=%d", v))    cfg.w_hi    = 8'(v);
        if ($value$plusargs("w_len=%d", v))   cfg.w_len   = 8'(v);
        if ($value$plusargs("r_len=%d", v))   cfg.r_len   = 8'(v);
        if ($value$plusargs("ref_max=%d", v)) cfg.ref_max = 6'(v);
    end

    logic                           hw_ready, hr_ready, hd_valid, kr_valid, kr_ready, kd_valid, kd_last;
    logic [DW-1:0]                  hd_data, kd_data;
    logic [C_AW-5:0]                kr_addr;
    logic [TAG_W-1:0]               kr_tag, kd_tag;
    logic [3:0]                     kd_word;
    wire  [15:0]                    kr_mask = '1;       // whole blocks
    logic [2:0]                     ph_nck, n_ck;
    logic                           ph_col_v, ph_col_wr, ph_col_ap, ph_row_v, ph_row_lane, ph_wd_v, ph_rd_v;
    logic [1:0]                     ph_col_p, ph_col_m;
    logic [PB_W-1:0]                ph_col_pb, ph_row_pb;
    logic [COL_W-1:0]               ph_col_col;
    row_op_e                        ph_row_op;
    logic [ROW_W-1:0]               ph_row_row;
    logic [2*DW-1:0]                ph_wd, ph_rd;
    row_cmd_t [N_PC-1:0][PH-1:0]    row;
    col_cmd_t [N_PC-1:0][PH-1:0]    col;
    logic [N_PC-1:0][PH-1:0]        wd_valid, rd_valid;
    logic [N_PC-1:0][PH-1:0][255:0] wd_data, rd_data;
    logic [N_PC-1:0][31:0]          viol;
    logic [31:0]                    n_pin;
    stat_t [N_PC-1:0]               devs;
    hbm_stat_t                      stat;
    hbm_ctrl_ram #(.N_PC(N_PC), .A_W(C_AW), .N_SID(HBM4_SID), .WB_LG(WB_LG), .TAG_W(TAG_W)) u_ctrl (
        .hw_valid(w_valid), .hw_addr(C_AW'(w_addr)), .hw_data(w_data[DW-1:0]), .hr_valid(r_valid), .hr_addr(C_AW'(r_addr)), .*);
    hbm4_phy #(.N_PC(N_PC), .RATE(RATE), .PRESET(PRESET), .PH(PH)) u_phy (.*, .n_err(n_pin));
    for (genvar i = 0; i < N_PC; i++) begin : g_pc
        hbm4_pc #(.RATE(RATE), .PRESET(PRESET), .PH(PH), .ID(i)) u_pc (
            .clk, .rst_n, .n_ck, .row(row[i]), .col(col[i]), .wd_valid(wd_valid[i]), .wd_data(wd_data[i]), .rd_valid(rd_valid[i]), .rd_data(rd_data[i]),
            .n_viol(viol[i]), .first_rules(), .first_ck(), .stat(devs[i]), .trace_on(1'b0));
    end
    assign w_ready = hw_ready;
    assign r_ready = hr_ready;
    assign d_valid = hd_valid;
    assign d_data  = 2048'(hd_data);

    // ------------------------------------------------------------------ port K: attention beside the ring
    function automatic logic [DW-1:0] untouched(input int a);
        for (int i = 0; i < N_PC; i++) untouched[256*i +: 256] = init_cell(i, word_key(a, HBM4_SID));
    endfunction
    bit     busy [1 << TAG_W];
    int     at [1 << TAG_W];
    int     left, tok, next;
    longint now, n_k, w_wait, r_wait, k_sum;
    longint k_t [1 << TAG_W];
    int     k_max;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int i = 0; i < 1 << TAG_W; i++) busy[i] = 1'b0;
            left = 0; tok = 0; next = 0; now = 0; n_k = 0; w_wait = 0; r_wait = 0; k_sum = 0; k_max = 0;
            n_w      <= '0;
            n_r      <= '0;
            kr_valid <= 1'b0;
        end else begin
            now = now + 1;
            if (w_valid) if (w_ready) n_w <= n_w + 1; else w_wait = w_wait + 1;
            if (r_valid) if (r_ready) n_r <= n_r + 1; else r_wait = r_wait + 1;
            if (kd_valid) begin
                int t;
                t = int'(kd_tag);
                if (!busy[t] || kd_data != untouched(at[t]) || kd_last != (at[t] % 16 == 15) || int'(kd_word) != at[t] % 16) $fatal(1, "port K: word %0d is wrong", at[t]);
                at[t] = at[t] + 1;
                n_k   = n_k + 1;
                if (kd_last) begin
                    busy[t] = 1'b0;
                    k_sum   = k_sum + now - k_t[t];
                    if (int'(now - k_t[t]) > k_max) k_max = int'(now - k_t[t]);
                end
            end
            if (kr_valid && kr_ready) begin
                busy[int'(kr_tag)] = 1'b1;
                at[int'(kr_tag)]   = 16 * int'(kr_addr);
                k_t[int'(kr_tag)]  = now;
            end
            tok = tok + k_load;
            if (tok >= 1024) begin
                tok = tok - 1024;
                if (k_load < 1024 || left < 32) left = left + 1;
            end
            if (!kr_valid || kr_ready) begin
                kr_valid <= 1'b0;
                if (left >= 16)
                    for (int t = 0; t < 1 << TAG_W; t++)
                        if (!busy[t] && left >= 16) begin
                            left     = left - 16;
                            next     = k_seq != 0 ? (next + 1) % BLOCKS : $urandom_range(BLOCKS - 1);
                            kr_valid <= 1'b1;
                            kr_tag   <= TAG_W'(t);
                            kr_addr  <= (C_AW-4)'(K_BASE + next);
                            break;
                        end
            end
            for (int i = 0; i < N_PC; i++) if (viol[i] != '0) $fatal(1, "pseudo-channel %0d: %0d timing rules broken", i, viol[i]);
            if (n_pin != '0) $fatal(1, "%0d clashes on shared pins", n_pin);
        end

    // ------------------------------------------------------------------ totals
    string file;
    int    fd;
    final if ($value$plusargs("slice=%s", file)) begin
        fd = $fopen(file, "w");
        $fwrite(fd, "{\"rate_mbps\": %0d, \"preset\": %0d, \"k_load\": %0d, \"k_seq\": %0d, \"k_share\": %0d, \"cycles\": %0d, ", rate, preset, k_load, k_seq, cfg.k_share, now);
        $fwrite(fd, "\"words_written\": %0d, \"words_read\": %0d, \"words_attention\": %0d, ", n_w, n_r, n_k);
        $fwrite(fd, "\"cycles_write_waits\": %0d, \"cycles_read_waits\": %0d, \"block_latency\": %0d, \"block_latency_max\": %0d, ",
                w_wait, r_wait, n_k != 0 ? 16 * k_sum / n_k : 0, k_max);
        $fwrite(fd, "\"activates\": %0d, \"refreshes\": %0d, \"turnarounds\": %0d, \"violations\": 0}\n", stat.act, stat.refr, stat.turn);
        $fclose(fd);
    end
endmodule
`default_nettype wire
