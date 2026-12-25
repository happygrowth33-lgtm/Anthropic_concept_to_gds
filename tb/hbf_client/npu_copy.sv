// npu_copy: the copy engine that the control processor of the NPU has for one HBF channel, behavioural. Python (host.py)
// gives it jobs and reads the answers from the file +hostlog=. Its memory stands for a piece of HBM.
//
// A job is `n` bursts of len + 1 beats: burst k goes to addr + k * step, its data lie at beat mem + k * mstep. With a
// span it goes to addr + (k * step) mod span (reads that jump about in a piece of the flash, or first halves of some
// pages and then their second halves); written data then lie in the memory as they will in the flash. Flash
// commands take turns on the four ports, ADMIN commands (user[1:0] = 10) all go to port 0 and have one ID.
// One job of each direction can run at a time; at most `most` bursts of it are under way.
//   W now k status info ns       answer to burst k of the write job
//   R now k status info ns beats answer to burst k of the read job: the worst status, and how many beats had one
// Read beats with a status other than 0 and 5 do not go into the memory.
`default_nettype none
module npu_copy #(
    parameter int HM_LG = 18                    // beats of 64 bytes in the memory, log2
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // write job
    input  wire                 w_go,           // rising edge
    input  wire  [35:0]         w_addr0, w_step,
    input  wire  [7:0]          w_len,
    input  wire  [8:0]          w_user,
    input  wire  [31:0]         w_mem, w_mstep, w_n, w_gap,     // w_gap: cycles between the starts of two bursts
    input  wire  [35:0]         w_span,         // bytes, 0: no limit
    input  wire  [7:0]          w_most,
    output logic                w_busy,
    output logic [31:0]         w_done, w_bad,
    // read job
    input  wire                 r_go,
    input  wire  [35:0]         r_addr0, r_step,
    input  wire  [7:0]          r_len,
    input  wire  [8:0]          r_user,
    input  wire  [31:0]         r_mem, r_mstep, r_n, r_gap,
    input  wire  [35:0]         r_span,         // bytes, 0: no limit
    input  wire  [7:0]          r_most,
    output logic                r_busy,
    output logic [31:0]         r_done, r_bad,
    input  wire  [9:0]          cfg_hold_pm,    // cycles per 1000 in which answers and data are not taken

    // Python's view of the memory
    input  wire                 hm_we,
    input  wire  [31:0]         hm_addr,
    input  wire  [511:0]        hm_d,
    output logic [511:0]        hm_q,

    output logic [3:0]          ar_valid,
    input  wire  [3:0]          ar_ready,
    output logic [3:0][13:0]    ar_id,
    output logic [3:0][35:0]    ar_addr,
    output logic [3:0][7:0]     ar_len,
    output logic [3:0][8:0]     ar_user,
    input  wire  [3:0]          r_valid,
    output logic [3:0]          r_ready,
    input  wire  [3:0][13:0]    r_id,
    input  wire  [3:0][511:0]   r_data,
    input  wire  [3:0][8:0]     r_st,           // RUSER
    output logic [3:0]          aw_valid,
    input  wire  [3:0]          aw_ready,
    output logic [3:0][13:0]    aw_id,
    output logic [3:0][35:0]    aw_addr,
    output logic [3:0][7:0]     aw_len,
    output logic [3:0][8:0]     aw_user,
    output logic [3:0]          wd_valid,
    input  wire  [3:0]          wd_ready,
    output logic [3:0][511:0]   wd_data,
    output logic [3:0]          wd_last,
    input  wire  [3:0]          b_valid,
    output logic [3:0]          b_ready,
    input  wire  [3:0][13:0]    b_id,
    input  wire  [3:0][8:0]     b_user
);
    localparam logic [5:0] CP = 6'h3F;          // low bits of all IDs of the control processor, see npu_hbf_join
    logic [511:0] mem [1 << HM_LG];
    int           fd;
    longint       now;
    string        fn;
    initial begin
        if ($value$plusargs("hm=%s", fn)) $readmemh(fn, mem);
        if (!$value$plusargs("hostlog=%s", fn)) fn = "host.log";
        fd = $fopen(fn, "w");
    end
    always_ff @(posedge clk) begin
        now  <= now + 1;
        hm_q <= mem[HM_LG'(hm_addr)];
    end
    function automatic logic [35:0] jump(input int k, input logic [35:0] step, span);
        return span == '0 ? 36'(k) * step : 36'(64'(k) * 64'(step) % 64'(span));
    endfunction
    function automatic logic [13:0] id_of(input int k, input logic [8:0] user);
        return {user[1:0] == 2'b10 ? 8'hFF : 8'(k % 255), CP};
    endfunction

    // ------------------------------------------------------------ writes: per port one burst after the other
    int      w_next, w_open, w_wait;            // next burst; bursts under way; cycles until the next one may start
    logic    w_go_q;
    int      w_k [4], w_beat [4];
    logic [3:0] w_act, w_aw;                    // a burst is at work; its AW has been taken
    longint  w_t [256];
    int      w_kof [256];
    logic [255:0] w_tag;                        // tags in use
    always_comb
        for (int p = 0; p < 4; p++) begin
            aw_valid[p] = w_act[p] && !w_aw[p];
            aw_id[p]    = id_of(w_k[p], w_user);
            aw_addr[p]  = w_addr0 + jump(w_k[p], w_step, w_span);
            aw_len[p]   = w_len;
            aw_user[p]  = w_user;
            wd_valid[p] = w_act[p] && w_beat[p] <= int'(w_len);
            wd_data[p]  = mem[HM_LG'(w_mem + (w_span == '0 ? 32'(w_k[p]) * w_mstep : 32'(jump(w_k[p], w_step, w_span) >> 6)) + 32'(w_beat[p]))];
            wd_last[p]  = w_beat[p] == int'(w_len);
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            w_go_q <= 1'b0; w_busy <= 1'b0; w_act <= '0; w_aw <= '0; b_ready <= '0;
            w_next = 0; w_open = 0; w_wait = 0; w_tag = '0;
            w_done <= '0; w_bad <= '0;
        end else begin
            w_go_q  <= w_go;
            b_ready <= {4{$urandom_range(999) >= 32'(cfg_hold_pm)}};
            if (w_wait > 0) w_wait--;
            if (w_go && !w_go_q) begin
                w_busy <= 1'b1; w_next = 0; w_wait = 0;
                w_done <= '0; w_bad <= '0;
            end
            for (int p = 0; p < 4; p++) begin
                if (aw_valid[p] && aw_ready[p]) w_aw[p] <= 1'b1;
                if (wd_valid[p] && wd_ready[p]) w_beat[p] <= w_beat[p] + 1;
                if (w_act[p] && (w_aw[p] || aw_ready[p]) && w_beat[p] + int'(wd_valid[p] && wd_ready[p]) > int'(w_len)) w_act[p] <= 1'b0;
                if (b_valid[p] && b_ready[p]) begin
                    automatic logic [7:0] g = b_id[p][13:6];
                    assert (w_tag[g]) else $error("npu_copy: an answer that nobody waits for");
                    $fwrite(fd, "W %0d %0d %0d %0d %0d\n", now, w_kof[g], b_user[p][5:2], b_user[p][8:6], now - w_t[g]);
                    w_tag[g] = 1'b0;
                    w_open--;
                    w_done <= w_done + 1;
                    if (b_user[p][5:2] != '0) w_bad <= w_bad + 1;
                end
            end
            if (w_busy && w_next < int'(w_n) && w_wait == 0 && w_open < int'(w_most)) begin
                automatic int p = w_user[1:0] == 2'b10 ? 0 : (w_next + int'(w_addr0[13:12])) % 4;
                automatic logic [13:0] id = id_of(w_next, w_user);
                if (!w_act[p] && !w_tag[id[13:6]]) begin
                    w_act[p] <= 1'b1; w_aw[p] <= 1'b0; w_beat[p] <= 0; w_k[p] <= w_next;
                    w_tag[id[13:6]] = 1'b1; w_kof[id[13:6]] = w_next; w_t[id[13:6]] = now;
                    w_next++; w_open++;
                    w_wait = int'(w_gap);
                end
            end
            if (w_busy && w_next == int'(w_n) && w_open == 0) begin
                w_busy <= 1'b0;
                $fflush(fd);
            end
        end

    // ------------------------------------------------------------ reads
    int      r_next, r_open, r_wait;
    logic    r_go_q;
    int      r_k [4];
    longint  r_t [256];
    int      r_kof [256], r_beat [256], r_nbad [256];
    logic [6:0]   r_worst [256];
    logic [255:0] r_tag;
    always_comb
        for (int p = 0; p < 4; p++) begin
            ar_id[p]   = id_of(r_k[p], r_user);
            ar_addr[p] = r_addr0 + jump(r_k[p], r_step, r_span);
            ar_len[p]  = r_len;
            ar_user[p] = r_user;
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            r_go_q <= 1'b0; r_busy <= 1'b0; ar_valid <= '0; r_ready <= '0;
            r_next = 0; r_open = 0; r_wait = 0; r_tag = '0;
            r_done <= '0; r_bad <= '0;
        end else begin
            r_go_q  <= r_go;
            if (hm_we) mem[HM_LG'(hm_addr)] = hm_d;
            r_ready <= {4{$urandom_range(999) >= 32'(cfg_hold_pm)}};
            if (r_wait > 0) r_wait--;
            if (r_go && !r_go_q) begin
                r_busy <= 1'b1; r_next = 0; r_wait = 0;
                r_done <= '0; r_bad <= '0;
            end
            for (int p = 0; p < 4; p++) begin
                if (ar_valid[p] && ar_ready[p]) ar_valid[p] <= 1'b0;
                if (r_valid[p] && r_ready[p]) begin
                    automatic logic [7:0] g = r_id[p][13:6];
                    assert (r_tag[g]) else $error("npu_copy: read data that nobody waits for");
                    if (r_st[p][5:2] inside {4'h0, 4'h5}) mem[HM_LG'(r_mem + 32'(r_kof[g]) * r_mstep + 32'(r_beat[g]))] = r_data[p];
                    if (r_st[p][5:2] != '0) begin
                        r_nbad[g]++;
                        if (r_worst[g][3:0] inside {4'h0, 4'h5}) r_worst[g] = r_st[p][8:2];
                    end
                    r_beat[g]++;
                    if (r_beat[g] == int'(r_len) + 1) begin
                        $fwrite(fd, "R %0d %0d %0d %0d %0d %0d\n", now, r_kof[g], r_worst[g][3:0], r_worst[g][6:4], now - r_t[g], r_nbad[g]);
                        r_tag[g] = 1'b0;
                        r_open--;
                        r_done <= r_done + 1;
                        if (!(r_worst[g][3:0] inside {4'h0, 4'h5})) r_bad <= r_bad + 1;
                    end
                end
            end
            if (r_busy && r_next < int'(r_n) && r_wait == 0 && r_open < int'(r_most)) begin
                automatic int p = r_user[1:0] == 2'b10 ? 0 : (r_next + int'(r_addr0[13:12])) % 4;
                automatic logic [13:0] id = id_of(r_next, r_user);
                if ((!ar_valid[p] || ar_ready[p]) && !r_tag[id[13:6]]) begin
                    ar_valid[p] <= 1'b1; r_k[p] <= r_next;
                    r_tag[id[13:6]] = 1'b1; r_kof[id[13:6]] = r_next; r_t[id[13:6]] = now;
                    r_beat[id[13:6]] = 0; r_nbad[id[13:6]] = 0; r_worst[id[13:6]] = '0;
                    r_next++; r_open++;
                    r_wait = int'(r_gap);
                end
            end
            if (r_busy && r_next == int'(r_n) && r_open == 0) begin
                r_busy <= 1'b0;
                $fflush(fd);
            end
        end
    final $fclose(fd);
endmodule
`default_nettype wire
