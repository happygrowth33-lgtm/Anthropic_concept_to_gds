// tb_mcu_die: the real top of the base die with all 16 channels, the processor with its core and its ROM; only the inside of the channels is light
// (ch_light.svh). It shows that every wire between the processor and the channels ends where it should, through all bands on both sides: the host, over any
// channel, lets the program in the ROM read, write and watch the registers of all channels, and each channel tells the number of its own pins.
`timescale 1ps/1ps
`default_nettype none
module tb_mcu_die
    import hbf_mgt_pkg::*;
    import hbf_mcu_pkg::*;
#(
    parameter int NCH = 16, PL_LG = 4, BLK_LG = 4, BANK_LG = 12, NTS = 16
);
    int unsigned n_err = 0, n_acc = 0, n_cmd = 0;
    task automatic bad(string what);
        n_err++;
        if (n_err <= 15) $display("%0t WRONG: %s", $time, what);
    endtask
    task automatic want(string what, logic [31:0] got, logic [31:0] exp);
        if (got !== exp) bad($sformatf("%s is %h, should be %h", what, got, exp));
    endtask

    // ------------------------------------------------------------ pins of the die
    logic refclk = 0, resetsb_n = 0, resetbd_n = 0, ready, cattrip, por_n = 0, vdd_ok = 0, test_en = 0, tck = 0, tms = 0, trst_n = 0, tdi = 0, tdo, tdo_oe, uart_rx = 1, uart_tx;
    logic [3:0]          strap = 0;
    logic [2:0]          chipid = 3'd5;
    logic [7:0]          tj = 80;
    logic [1:0]          temp_range;
    logic [NTS-1:0][9:0] ts = '0;
    logic                phy_sb_rst_n;
    logic [NCH-1:0]      phy_mb_rst_n, lclk = '0, r_lp_valid, r_lp_irdy, r_pl_trdy = '0, r_pl_valid = '0, r_pl_error = '0, r_pl_stallreq = '0, r_lp_stallack, r_pl_inband_pres = '0,
                         r_pl_clk_req = '0, r_lp_clk_ack, r_lp_wake_req, r_pl_wake_ack = '0, r_lp_linkerror, r_pl_trainerror = '0, r_lp_cfg_vld, r_pl_cfg_crd = '0, r_pl_cfg_vld = '0, r_lp_cfg_crd;
    logic [NCH-1:0][2047:0] r_lp_data, r_pl_data = '0;
    logic [NCH-1:0][3:0]    r_lp_state_req, r_pl_state_sts = '0;
    logic [NCH-1:0][31:0]   r_lp_cfg, r_pl_cfg = '0;
    logic [NCH-1:0][1:0]    nc_valid, nc_ready = '0, nr_ready = '0, nd_valid, nd_free, nq_valid = '0, ni_valid;
    logic [NCH-1:0][1:0][2:0]                nc_op, nc_lvl;
    logic [NCH-1:0][1:0][PL_LG-1:0]          nc_plane, nd_plane, ni_plane;
    logic [NCH-1:0][1:0][PB_W+BLK_LG-1:0]    nc_row;
    logic [NCH-1:0][(1<<PL_LG)-1:0]          np_data = '0, np_idle = '0, np_fail = '0;
    logic [NCH-1:0][1:0][4:0]                nd_beat, ni_beat;
    logic [NCH-1:0][1:0][1151:0]             nq_data = '0, ni_data;
    hbf_base_die #(.NCH(NCH), .PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(2), .SPARES(2), .STAGES(1), .T_ANSWER(40), .T_DRAIN(300), .BOOT_LIMIT(3000), .NTS(NTS), .BANK_LG(BANK_LG),
        .WD_START(400_000), .LIFE(60_000)) u_die (.*);

    initial forever #5000 refclk = !refclk;
    logic [1:0] base = '0;                              // two clocks for the channels, as fast as needed only
    initial begin #7; forever #1900 base[0] = !base[0]; end
    initial begin #3; forever #2600 base[1] = !base[1]; end
    for (genvar c = 0; c < NCH; c++) begin : clocks
        always @(base[c % 2]) lclk[c] = base[c % 2];
        initial r_pl_cfg[c] = 32'h100 | c;
    end
    task automatic settle(int n); repeat (n) @(posedge refclk); endtask

    // ------------------------------------------------------------ the host, over channel c
    task automatic host(input int c, input logic we, input logic [11:0] a, input logic [31:0] d, output logic [31:0] q);
        automatic int t = 0;
        @(posedge lclk[c]);
        r_pl_data[c][45:0] <= {d, a, we, 1'b1};
        do begin @(posedge lclk[c]); t++; end while (!r_lp_data[c][0] && t < 4000);
        if (t >= 4000) bad($sformatf("no answer to the host at channel %0d", c));
        q = r_lp_data[c][32:1];
        r_pl_data[c][0] <= 0;
        n_acc++;
        repeat (2) @(posedge lclk[c]);
    endtask
    function automatic logic [11:0] at(logic [4:0] n); return {5'b00101, n, 2'b00}; endfunction
    task automatic command(input int c, input logic [31:0] cmd, input logic [31:0] arg, output logic [15:0] ans, output logic [31:0] data);
        logic [31:0] q; automatic int t = 0;
        host(c, 1, at(H_ARG), arg, q); host((c + 5) % NCH, 1, at(H_CMD), cmd, q);
        do begin settle(40); host((c + 11) % NCH, 0, at(H_ANS), 0, q); t++; end while (q[31] && t < 6000);     // the first one waits until the ROM has checked itself
        if (q[31]) bad($sformatf("no answer to the command %h", cmd));
        ans = q[15:0];
        host((c + 2) % NCH, 0, at(H_DATA), 0, data);
        n_cmd++;
    endtask

    initial begin $assertoff; #150ns $asserton; end     // resets are levels in silicon, but edges in a simulator
    initial begin
        logic [31:0] q, d; logic [15:0] ans; int t;
        settle(20); por_n = 1; vdd_ok = 1; settle(10); resetsb_n = 1; settle(200);
        host(3, 1, 12'h240, 1, q); settle(60); resetbd_n = 1;       // low while the voltages are ready (hbf_rst)
        for (t = 0; t < 20_000 && !ready; t++) settle(1);
        if (!ready) bad("no READY");
        for (int c = 0; c < NCH; c++) begin host(c, 0, at(H_CTL), 0, q); want($sformatf("H_CTL over channel %0d, held", c), q, 0); end
        host(9 % NCH, 1, at(H_CTL), 1, q);
        for (t = 0; t < 2000; t++) begin host(t % NCH, 0, at(H_STS), 0, q); if (q[23:16] == 8'h01) break; settle(50); end
        if (q[23:16] != 8'h01) bad($sformatf("the ROM does not run, H_STS %h", q));
        for (int c = 0; c < NCH; c++) begin host(c, 0, at(H_STS), 0, d); want($sformatf("H_STS over channel %0d", c), d & 32'hFFFF_00FF, q & 32'hFFFF_00FF); end

        // registers: each channel tells its own number
        for (int c = NCH - 1; c >= 0; c--) begin
            command(c, 2, 32'h0040_0380 + (c << 18), ans, d);
            want($sformatf("register 0x380 of channel %0d", c), {d[31:4], ans[3:0]}, {4'hA, 3'd0, 5'(c), 16'h0038, 4'h1});
        end
        // writes: first all, then all are read
        host(0, 1, at(H_CTL), 9, q);
        for (int c = 0; c < NCH; c++) begin command(c, 32'h4003_F803 + (c << 26), 32'hBEEF_0000 + 32'h11 * c, ans, d); want($sformatf("write into channel %0d", c), 32'(ans), 1); end
        for (int c = 0; c < NCH; c++) begin command(c, 2, 32'h0040_03F8 + (c << 18), ans, d); want($sformatf("what was written into channel %0d", c), d, 32'hBEEF_0000 + 32'h11 * c); end
        // levels: only the one of channel c
        for (int c = 0; c < NCH; c++) begin
            r_pl_cfg[c][10:9] = 2'b11; settle(300);
            command(c, 2, 32'h30, ans, d); want($sformatf("interrupt of channel %0d alone", c), d, 32'd1 << c);
            command(c, 2, 32'h14, ans, d); want($sformatf("fatal of channel %0d alone", c), d, 32'd1 << c);
            r_pl_cfg[c][10:8] = 3'b000; settle(300);
            command(c, 2, 32'h10, ans, d); want($sformatf("channel %0d alone does not run", c), d, 32'((1 << NCH) - 1) & ~(32'd1 << c));
            r_pl_cfg[c][8] = 1'b1; settle(20);
        end
        command(7 % NCH, 2, 32'h30, ans, d); want("interrupts, all fallen", d, 0);
        command(7 % NCH, 4, 32'h1F, ans, d); want("self test of the ROM while every channel tells its own number", {d[15:0], ans}, 32'h0004_0001);
        for (int c = 0; c < NCH; c++) r_pl_cfg[c][7] = 1'b1;
        settle(4);
        command(7 % NCH, 4, 32'h1F, ans, d); want("self test of the ROM with the wires to all channels", {d[15:0], ans}, 1);
        r_pl_cfg[NCH - 1][7] = 1'b0; settle(4);
        command(7 % NCH, 4, 32'h1F, ans, d); want("self test of the ROM, the last channel is not like the others", {d[15:0], ans}, 32'h0004_0001);
        // sensors of the core dies
        for (int i = 0; i < NTS; i++) ts[i] = {2'b01, 8'(20 + i)};
        settle(1000);
        for (int i = 0; i < NTS; i++) begin command(i % NCH, 2, 32'h80 + 4 * i, ans, d); want($sformatf("sensor of core die %0d", i), d, 32'h100 + 20 + i); end
        $display("%0d channels: %0d accesses of the host to the always-on registers, %0d commands to the ROM", NCH, n_acc, n_cmd);
        if (n_err == 0) $display("PASSED"); else $display("FAILED: %0d", n_err);
        $finish;
    end
    initial begin #(64'd40_000_000_000); bad("no end"); $display("FAILED: %0d", n_err); $finish; end
endmodule
`default_nettype wire
