// tb_stack: one HBF stack at its UCIe modules. How many modules at which speed give the bandwidth of the specification?
//   +modules=16 +gts=32 +tr=2000 +groups=150      modules in use, line speed, NAND read time in ns, pages per lane and command
// All modules are offered the same commands, each takes them when it is ready, and they run independently. Prints one JSON line.
// +show=1000 also prints the progress every 1000 cycles.
`timescale 1ns/1ps
`default_nettype none
module tb_stack #(parameter int MODULES = 16, parameter int BANK_LG = 5);
    logic clk = 0, rst_n = 0;
    always #0.5 clk = ~clk;
    int unsigned modules = 16, gts = 32, tr = 2000, groups = 150, lat = 11, show = 0;
    logic [9:0]  pace;
    logic        go;
    logic [21:0] page;
    logic [MODULES-1:0]       rdy, up, err, offer;    // offer: the module has not taken the command yet
    logic [MODULES-1:0][31:0] beats, bad, fatal, replays;
    logic [MODULES-1:0][7:0]  viol;
    for (genvar m = 0; m < MODULES; m++) begin : mod
        ucie_module #(.BANK_LG(BANK_LG)) u (
            .clk, .rst_n, .cfg_burst(1'b1), .cfg_tr(16'(tr)), .cfg_lat(16'd30), .cfg_rate(10'd512), .cfg_retry_pm('0), .cfg_cecc_pm('0),
            .cfg_stall_pm('0), .cfg_wstall_pm('0), .cfg_bad_page('1), .cfg_shuffle(1'b1), .cfg_trdy_pm(pace), .cfg_wire(8'(lat)), .cfg_err('0),
            .cmd_valid(offer[m]), .cmd_ready(rdy[m]), .cmd_page(page), .cmd_groups(16'(groups)),
            .beats(beats[m]), .mismatches(bad[m]), .fatals(fatal[m]), .refreshes(), .senses(), .cycles(), .cmds(), .replays(replays[m]),
            .viol(viol[m]), .err_seen(err[m]), .link_up(up[m]));
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)  offer <= '0;
        else if (go) for (int m = 0; m < MODULES; m++) offer[m] <= m < modules;
        else         offer <= offer & ~rdy;
    function automatic longint total();
        total = 0;
        for (int m = 0; m < MODULES; m++) total += longint'(beats[m]);
    endfunction
    longint want, n, t_lo, t_hi, n_lo, n_hi, slow, fast, b_lo [MODULES];
    int     bads;
    initial begin
        void'($value$plusargs("modules=%d", modules)); void'($value$plusargs("gts=%d", gts));
        void'($value$plusargs("tr=%d", tr));           void'($value$plusargs("groups=%d", groups));
        void'($value$plusargs("lat=%d", lat));         void'($value$plusargs("show=%d", show));
        pace = 10'(1000 - 1000 * gts / 32); go = 0; page = 0;
        repeat (5) @(posedge clk); rst_n <= 1;
        while (!(&up)) @(posedge clk);
        for (int c = 0; c < 2; c++) begin
            page <= 22'(1000 * c); go <= 1; @(posedge clk); go <= 0;
            repeat (2) @(posedge clk);
            while (offer != 0) @(posedge clk);
        end
        want = 64'(modules) * 4 * 64 * groups * 2;
        t_lo = 0; t_hi = 0;
        for (int i = 0; i < 400_000 && t_hi == 0; i++) begin
            @(posedge clk); n = total();
            if (show > 0 && i % show == 0) $display("%0d ns: %0d of %0d beats, module 0 %0d, up %b, viol %0h, replays %0d", $time/1000, n, want, beats[0], up[0], viol[0], replays[0]);
            if (t_lo == 0 && n * 4 >= want) begin
                t_lo = $time; n_lo = n;
                for (int m = 0; m < MODULES; m++) b_lo[m] = longint'(beats[m]);
            end
            if (n * 10 >= want * 9) begin t_hi = $time; n_hi = n; end
        end
        slow = 1 << 60; fast = 0;
        for (int m = 0; m < modules; m++) begin
            if (longint'(beats[m]) - b_lo[m] < slow) slow = longint'(beats[m]) - b_lo[m];
            if (longint'(beats[m]) - b_lo[m] > fast) fast = longint'(beats[m]) - b_lo[m];
        end
        for (int i = 0; i < 100_000 && total() < want; i++) @(posedge clk);
        repeat (20) @(posedge clk);
        bads = 0;
        for (int m = 0; m < MODULES; m++) bads += int'(bad[m]) + int'(fatal[m]) + int'(viol[m] != 0) + int'(err[m]);
        $display("{\"modules\": %0d, \"gts\": %0d, \"tr_ns\": %0d, \"planes_per_channel\": %0d, \"stack_gbs\": %0.1f, \"module_gbs\": %0.1f, \"slowest_gbs\": %0.1f, \"fastest_gbs\": %0.1f, \"bytes_checked\": %0d, \"complete\": %0d, \"wrong\": %0d}",
            modules, gts, tr, 4 << BANK_LG, 64.0 * real'(n_hi - n_lo) * 1000.0 / real'(t_hi - t_lo) / ($time > 0 ? 1000.0 : 1.0),
            64.0 * real'(n_hi - n_lo) / real'(t_hi - t_lo) / real'(modules), 64.0 * real'(slow) / real'(t_hi - t_lo), 64.0 * real'(fast) / real'(t_hi - t_lo),
            total() * 64, total() == want, bads);
        $finish;
    end
endmodule
`default_nettype wire
