// dma_hbm: the port of a channel into its HBM, a model. 256-byte words; reads come back in order and cannot be stopped; a read that is accepted after a
// write to the same place returns the new word. It may take no writes for hundreds of cycles and go on with reads, and stand still altogether
// (both happen in the real controller during a refresh and when it turns the bus around).
// The memory is sparse: 32 GiB would not fit. What was never written is fill(1, ..). At the end every word that anybody has written goes to a file; with +sums=1
// only a check sum of it, and nothing is kept (copies of hundreds of megabytes; who reads such a word again gets what was there before).
// A line of the file: word, how often it was written, when it was written last, contents. With +wlog=<word> every write from this word on goes to hbm.log: word, time.
`default_nettype none
module dma_hbm import dma_tb_pkg::*; #(
    parameter int A_W = 25
) (
    input  wire               clk,
    input  wire               rst_n,
    input  longint            t_now,
    input  wire  [9:0]        cfg_rate,         // bytes per cycle, both ways together
    input  wire  [15:0]       cfg_lat,
    input  wire  [9:0]        cfg_stop_pm,      // chance per 1,000 cycles to stand still for up to 255
    input  wire  [9:0]        cfg_wstop_pm,     // the same for writes alone, up to 511
    input  wire  [15:0]       cfg_fair,         // a read that has stood here for so many cycles goes before the writes; 0: never, so writes at the full rate hold reads up without end
    input  wire               dump,             // changes: write the file +work=/hbm.out
    input  wire               w_valid,
    output logic              w_ready,
    input  wire  [A_W-1:0]    w_addr,
    input  wire  [2047:0]     w_data,
    input  wire               r_valid,
    output logic              r_ready,
    input  wire  [A_W-1:0]    r_addr,
    output logic              d_valid,
    output logic [2047:0]     d_data,
    output logic [31:0]       n_w, n_r,
    output int                most              // the longest time that a read has stood at the port
);
    logic [2047:0] mem [int];
    int            wcount [int];                // how often a word was written
    longint        wtime [int];
    int unsigned   total [int];                 // +sums: 64 numbers of 32 bits, number j times 2 j + 1
    bit            sums;
    int            wlog, flog;
    initial begin sums = $test$plusargs("sums") != 0; if (!$value$plusargs("wlog=%d", wlog)) wlog = 1 << 30; end
    logic [2047:0] dq [$];
    longint        tq [$];
    longint        now;
    int            credit, stop, wstop;
    function automatic logic [2047:0] get(input int a);
        if (mem.exists(a)) return mem[a];
        for (int q = 0; q < 4; q++) get[512*q +: 512] = fill(1, 32'(a) * 4 + 32'(q));
    endfunction
    int            waits;                       // cycles that a read has stood at the port
    logic          turn;                        // now it goes first
    assign turn    = cfg_fair != 0 && waits >= int'(cfg_fair) && r_valid;
    assign w_ready = credit >= (turn ? 512 : 256) && stop == 0 && wstop == 0;
    assign r_ready = credit >= (w_valid && wstop == 0 && !turn ? 512 : 256) && stop == 0;
    string dir;
    bit    loaded = 0;
    logic dump_q = 1'b0;
    always @(posedge clk) begin
        dump_q <= dump;
        if (dump != dump_q) begin
            automatic int f = $fopen({dir, "/hbm.out"}, "w");
            automatic int a;
            if (sums) begin if (total.first(a) != 0) do $fwrite(f, "%0d %0d %0d %0d\n", a, wcount[a], wtime[a], total[a]); while (total.next(a) != 0); end
            else if (mem.first(a) != 0) do $fwrite(f, "%0d %0d %0d %h\n", a, wcount[a], wtime[a], mem[a]); while (mem.next(a) != 0);
            $fclose(f);
            if (wlog < 1 << 30) $fflush(flog);
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            if (!loaded) begin                  // contents at the start: <word> <512 digits>
                automatic int f, a;
                automatic logic [2047:0] d;
                if (!$value$plusargs("work=%s", dir)) dir = ".";
                if (wlog < 1 << 30) flog = $fopen({dir, "/hbm.log"}, "w");
                f = $fopen({dir, "/hbm.txt"}, "r");
                if (f != 0) begin while ($fscanf(f, "%d %h", a, d) == 2) mem[a] = d; $fclose(f); end
                loaded = 1;
            end
            credit = 0; stop = 0; wstop = 0; now = 0; waits <= 0; most <= 0; dq.delete(); tq.delete();
            d_valid <= 1'b0; n_w <= 0; n_r <= 0;
        end else begin
            now++;
            waits <= r_valid && !r_ready ? waits + 1 : 0;
            if (waits > most) most <= waits;
            if (w_valid && w_ready) begin
                if (sums) begin
                    automatic int unsigned t = 0;
                    for (int j = 0; j < 64; j++) t += w_data[32*j +: 32] * 32'(2*j + 1);
                    total[int'(w_addr)] = t;
                end else mem[int'(w_addr)] = w_data;
                wcount[int'(w_addr)] = wcount.exists(int'(w_addr)) ? wcount[int'(w_addr)] + 1 : 1;
                wtime[int'(w_addr)] = t_now;
                if (int'(w_addr) >= wlog) $fwrite(flog, "%0d %0d\n", w_addr, t_now);
                credit -= 256; n_w <= n_w + 1;
            end
            if (r_valid && r_ready) begin
                dq.push_back(get(int'(r_addr))); tq.push_back(now + longint'(cfg_lat));
                credit -= 256; n_r <= n_r + 1;
            end
            credit = (credit + int'(cfg_rate) > 1024) ? 1024 : credit + int'(cfg_rate);
            d_valid <= 1'b0;
            if (tq.size() != 0 && tq[0] <= now && stop == 0) begin
                d_valid <= 1'b1;
                d_data  <= dq.pop_front();
                void'(tq.pop_front());
            end
            if (stop != 0) stop--;
            else if (cfg_stop_pm != 0 && $urandom_range(999) < 32'(cfg_stop_pm)) stop = int'($urandom_range(255, 1));
            if (wstop != 0) wstop--;
            else if (cfg_wstop_pm != 0 && $urandom_range(999) < 32'(cfg_wstop_pm)) wstop = int'($urandom_range(511, 1));
        end
endmodule
`default_nettype wire
