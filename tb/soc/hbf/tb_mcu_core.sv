// tb_mcu_core: the processor of the base die with its real core and real programs, between two real hbf_die_aon: one behind it, as in the die, one beside
// it as the die is today. 16 channels with the real ends of the wires; the bench is the host, the registers of the channels, the sensors.
//
// Programs: the ROM and the image of sw/hbf (two versions), and bad ones made for this test (prog/): one that hangs, one whose first instruction does not
// exist, one that says it works and hangs later, one that has gone wild.
// Reference: docs/design/hbf_ctl.md, sw/hbf/hbf.h (commands) and the specification: 8.8 (download), l. 816 to 818 (heat).
`timescale 1ps/1ps
`default_nettype none
module tb_mcu_core
    import hbf_die_pkg::*;
    import hbf_mcu_pkg::*;
#(
    parameter int NCH = 16, BANK_LG = 12, LIMIT = 2048, LIFE = 30_000, WD_START = 400_000, NTS = 16
);
    localparam int FAR = 8, LEFT = NCH / 2, WORDS = 1 << (BANK_LG - 2);
    int unsigned n_err = 0, n_twin = 0, n_hosts = 0, n_wild = 0, n_wr = 0, host_longest = 0, n_open = 0;
    string at_op = "start", dir = ".";
    int    part = 0;                                    // +part=1: ROM, damaged and good images, events; 2: images that hang; 3: heat, a wild image, resets; 0: all
    string last_op = "";
    int    n_op = 0;
    bit begun = 0;                                      // before the first power-up flip-flops hold random values
    task automatic bad(string what);
        if (!begun) return;
        n_err++;
        if (at_op != last_op) begin last_op = at_op; n_op = 0; end
        n_op++;
        if (n_op <= 4) $display("%0t WRONG (%s): %s", $time, at_op, what);      // the first ones of every phase
    endtask
    task automatic want(string what, logic [31:0] got, logic [31:0] exp);
        if (got !== exp) bad($sformatf("%s is %h, should be %h", what, got, exp));
    endtask
    function automatic int rnd(int lo, int hi); return $urandom_range(hi, lo); endfunction
    function automatic bit one_in(int n); return $urandom_range(n - 1) == 0; endfunction

    // ------------------------------------------------------------ clocks, pins
    logic clk = 0, lclk = 0;
    int   cyc = 0;
    initial forever #5000 clk = !clk;
    initial begin automatic int h = rnd(2600, 5400); #3; forever #(h) lclk = !lclk; end
    always @(posedge clk) cyc <= cyc + 1;
    function automatic real us(int n); return real'(n) / 100.0; endfunction         // 100 MHz
    logic             por_n = 0, vdd_ok = 0, resetsb_n = 0, resetbd_n = 0;
    logic [3:0]       strap = 0;
    logic [7:0]       tj = 80;
    logic [NTS-1:0][9:0] ts = '0;

    always @(posedge por_n) begun = 1;
    // ------------------------------------------------------------ the two dies
    all_t [1:0]          a_all, b_all, t_all;
    cmd_t [1:0][FAR-1:0] a_cmd, t_cmd;
    rsp_t [1:0][FAR-1:0] rsp;
    logic [1:0][FAR-1:0] b_dn, b_up;
    logic [7:0]          tj_aon;
    logic                ready, cattrip_aon, cattrip, ready_t, cattrip_t, uart_tx;
    logic [1:0]          range, range_t;
    hbf_die_aon #(.NCH(NCH), .LEFT(LEFT), .FAR(FAR), .T_ANSWER(40), .T_DRAIN(300), .BOOT_LIMIT(3000)) u_aon (.clk, .por_n, .vdd_ok, .resetsb_n, .resetbd_n,
        .strap, .chipid(3'd2), .tj(tj_aon), .ready, .cattrip(cattrip_aon), .temp_range(range),
        .l_all(a_all[0]), .l_cmd(a_cmd[0]), .l_rsp(rsp[0]), .r_all(a_all[1]), .r_cmd(a_cmd[1]), .r_rsp(rsp[1]));
    hbf_die_aon #(.NCH(NCH), .LEFT(LEFT), .FAR(FAR), .T_ANSWER(40), .T_DRAIN(300), .BOOT_LIMIT(3000)) u_today (.clk, .por_n, .vdd_ok, .resetsb_n, .resetbd_n,
        .strap, .chipid(3'd2), .tj, .ready(ready_t), .cattrip(cattrip_t), .temp_range(range_t),
        .l_all(t_all[0]), .l_cmd(t_cmd[0]), .l_rsp(rsp[0]), .r_all(t_all[1]), .r_cmd(t_cmd[1]), .r_rsp(rsp[1]));
    hbf_mcu #(.NCH(NCH), .LEFT(LEFT), .FAR(FAR), .NTS(NTS), .BANK_LG(BANK_LG), .LIMIT(LIMIT), .LIFE(LIFE), .WD_START(WD_START)) dut (.refclk(clk), .por_n, .vdd_ok, .strap,
        .tj, .tj_aon, .ts, .ready, .cattrip_aon, .cattrip, .temp_range(range), .a_all, .b_all, .a_cmd, .b_rsp(rsp), .b_dn, .b_up,
        .test_en(1'b0), .tck(1'b0), .tms(1'b0), .trst_n(1'b0), .tdi(1'b0), .tdo(), .tdo_oe(), .uart_rx(1'b1), .uart_tx);

    // ------------------------------------------------------------ channels
    logic [NCH-1:0] l_run = '0, l_fatal = '0, l_tab = '0, l_irq = '0, ch_on, h_req = '0, h_we = '0, h_done, h_bg = '0, claim = '0;
    logic [NCH-1:0][11:0] h_a = '0;
    logic [NCH-1:0][31:0] h_d = '0, h_q;
    logic [NCH-1:0][31:0] scratch;
    int             writes [NCH], reads [NCH];          // of the program
    bit             open = 0;                           // the host has allowed writes
    logic           calm = 1;
    for (genvar c = 0; c < NCH; c++) begin : ch
        localparam int S = c < LEFT ? 0 : 1, K = c < LEFT ? LEFT - 1 - c : c - LEFT;
        cmd_t cmd;
        assign cmd = a_cmd[S][K];
        logic rst_sb_n, s_on, aon;
        assign aon = b_all[S].aon_rst_n;
        hbf_sync_rst u_r (.clk(lclk), .arst_n(aon), .srst_n(1'b1), .rst_n(rst_sb_n));
        hbf_sync     u_o (.clk(lclk), .rst_n(rst_sb_n), .d(cmd.ch_on), .q(s_on));
        assign ch_on[c] = cmd.ch_on;
        logic        aqv, aqw;
        logic [11:0] aqa;
        logic [31:0] aqd;
        hbf_sync_req #(.QW(45), .AW(32)) u_aq (.s_clk(lclk), .s_rst_n(rst_sb_n), .s_valid(h_req[c]), .s_q({h_we[c], h_a[c], h_d[c]}), .s_done(h_done[c]), .s_a(h_q[c]),
            .d_clk(clk), .d_rst_n(aon), .d_valid(aqv), .d_q({aqw, aqa, aqd}), .d_ack(cmd.aq_ack), .d_a(b_all[S].aq_rdata));
        assign rsp[S][K] = '{rq_valid: 1'b0, rq_type: 2'b00, quiet: 1'b1, part_rst_n: {cmd.ch_rst_n, cmd.link_rst_n, cmd.adp_rst_n}, aq_valid: aqv, aq_we: aqw, aq_addr: aqa,
                             aq_wdata: aqd, run: l_run[c] && s_on, fatal: l_fatal[c], stopped: 1'b0, tables_ok: l_tab[c], awake: cmd.ch_rst_n, default: 1'b0};
        // registers of the channel: the host's and the program's
        logic        sv, sa = 0, sw, se = 0, hv = 0, ha, he;
        logic [19:0] sadr, hadr = 0;
        logic [31:0] sd, sq = 0, hq;
        int          n = 0, wait_h = 0;
        hbf_mcu_ch u_end (.refclk(clk), .aon_rst_n(aon), .dn(b_dn[S][K]), .up(b_up[S][K]), .lclk, .rst_n(rst_sb_n), .ch_on(s_on), .irq(l_irq[c]),
            .h_valid(hv), .h_ack(ha), .h_we(1'b0), .h_mmio(1'b1), .h_addr(hadr), .h_wdata('0), .h_rdata(hq), .h_err(he), .sb_valid(sv), .sb_ack(sa), .sb_we(sw), .sb_mmio(),
            .sb_addr(sadr), .sb_wdata(sd), .sb_rdata(sq), .sb_err(se));
        function automatic logic [31:0] value(logic [19:0] a);
            if (a[17:0] == 18'h3F8) return scratch[c];
            if (a[17:2] == 16'hC0 || a[17:2] == 16'hC1) return 32'h4642_4801 + 32'(a[2]);   // 0x300, 0x304: the same in all channels
            return {4'h5, 8'(c), a};
        endfunction
        initial begin scratch[c] = 32'hC0DE_0000 | c; writes[c] = 0; reads[c] = 0; end
        always @(posedge lclk) begin
            sa <= 0;
            if (!sv || sa || !rst_sb_n) n <= rnd(1, 12);
            else if (n != 0) n <= n - 1;
            else begin
                sa <= 1; se <= sadr[11:8] == 4'd6; sq <= sw || sadr[11:8] == 4'd6 ? '0 : value(sadr);
                if (sadr[19:18] == 0) begin
                    if (sw && begun) begin
                        writes[c]++; n_wr++;
                        if (!open) bad($sformatf("a write of the program at channel %0d, register %h: the host has not allowed any", c, sadr));
                        if (sadr[17:0] == 18'h3F8) scratch[c] <= sd;
                    end else reads[c]++;
                end
            end
            // the host looks at registers of the channel, too; address bit 18 marks it
            if (!rst_sb_n || !s_on) begin hv <= 0; wait_h <= 0; end
            else if (ha) begin
                hv <= 0; wait_h <= 0; n_hosts++;
                if (hq != (hadr[11:8] == 4'd6 ? 0 : value(hadr))) bad($sformatf("channel %0d: the host read %h at %h", c, hq, hadr));
                if (wait_h > host_longest) host_longest = wait_h;
                if (wait_h > 40) bad($sformatf("channel %0d: the host waited %0d cycles", c, wait_h));
            end else if (hv) wait_h <= wait_h + 1;
            else if (!calm && one_in(60)) begin hv <= 1; hadr <= {2'b01, 6'd0, 10'($urandom()), 2'b00}; end
        end
        // background: always-on registers of today
        initial begin
            #1;
            forever begin
                repeat (rnd(20, 900)) @(posedge lclk);
                if (!calm && !claim[c] && rst_sb_n && !h_req[c]) begin
                    h_bg[c] = 1;
                    h_we[c] <= one_in(6); h_a[c] <= 12'(4 * rnd(0, 159)); h_d[c] <= 32'($urandom()) | 32'd1; h_req[c] <= 1;
                    do @(posedge lclk); while (!h_done[c] && rst_sb_n);
                    h_req[c] <= 0;
                    h_bg[c] = 0;
                end
            end
        end
    end
    for (genvar k = 0; k < FAR; k++) begin : none
        if (k >= LEFT) begin : l assign rsp[0][k] = '0; assign b_up[0][k] = 1'b0; end
        if (k >= NCH - LEFT) begin : r assign rsp[1][k] = '0; assign b_up[1][k] = 1'b0; end
    end

    function automatic bit aon_ok(); return a_all[0].aon_rst_n; endfunction
    task automatic host(input logic we, input logic [11:0] a, input logic [31:0] d, output logic [31:0] q);
        automatic int c = rnd(0, NCH - 1);
        q = 'x;
        claim[c] = 1;
        while (h_bg[c] || h_req[c]) @(posedge lclk);
        if (aon_ok()) begin
            @(posedge lclk);
            h_we[c] <= we; h_a[c] <= a; h_d[c] <= d; h_req[c] <= 1;
            do @(posedge lclk); while (!h_done[c] && aon_ok());
            q = h_q[c];
            h_req[c] <= 0;
        end
        claim[c] = 0;
    endtask
    task automatic hwr(input logic [4:0] n, input logic [31:0] d); logic [31:0] q; host(1, {5'b00101, n, 2'b00}, d, q); endtask
    task automatic hrd(input logic [4:0] n, output logic [31:0] q); host(0, {5'b00101, n, 2'b00}, 0, q); endtask
    task automatic hwant(string what, logic [4:0] n, logic [31:0] mask, logic [31:0] exp); logic [31:0] q; hrd(n, q); want(what, q & mask, exp); endtask
    task automatic settle(int n); repeat (n) @(posedge clk); endtask
    // waits until H_STS under a mask has a value
    task automatic until_sts(string what, logic [31:0] mask, logic [31:0] exp, int limit, output int took);
        logic [31:0] q; automatic int t0 = cyc;
        do begin hrd(H_STS, q); settle(20); end while ((q & mask) != exp && cyc - t0 < limit);
        took = cyc - t0;
        if ((q & mask) != exp) bad($sformatf("%s: H_STS is %h after %0d cycles, bits %h should be %h", what, q, took, mask, exp));
    endtask
    task automatic command(input logic [31:0] cmd, input logic [31:0] arg, output logic [15:0] ans, output logic [31:0] data, input int limit = 200_000);
        logic [31:0] q; automatic int t0 = cyc;
        hwr(H_ARG, arg); hwr(H_CMD, cmd);
        do begin settle(50); hrd(H_ANS, q); end while (q[31] && cyc - t0 < limit);
        if (q[31]) bad($sformatf("no answer to command %h", cmd));
        ans = q[15:0];
        hrd(H_DATA, data);
    endtask

    // ------------------------------------------------------------ in every cycle
    bit         held = 1, may_trip = 0, may_lift = 0;   // the processor is held in reset; the program may have raised CATTRIP, the temperature
    int         ts_top;
    always_comb begin ts_top = 0; for (int i = 0; i < NTS; i++) if (ts[i][8] && int'(ts[i][7:0]) > ts_top) ts_top = int'(ts[i][7:0]); end
    int         ts_old = 0;                             // largest of the sensors in the last rounds
    int         ts_t = 0;
    always @(posedge clk) begin
        ts_t <= ts_top >= ts_old ? 0 : ts_t + 1;
        if (ts_top >= ts_old || ts_t > 4 * 8 * NTS + 60) ts_old <= ts_top;
    end
    always @(clk) if (por_n) begin
        #200;
        n_twin++;
        if (cattrip < cattrip_t || (cattrip != cattrip_t && !may_trip)) bad($sformatf("CATTRIP %0d, today's die %0d", cattrip, cattrip_t));
        if (tj_aon < tj || (!may_lift && int'(tj_aon) > (int'(tj) > ts_old ? int'(tj) : ts_old))) bad($sformatf("the channels see %0d, tj %0d, sensors %0d", tj_aon, tj, ts_old));
        if ({ready, range} != {ready_t, range_t} || a_cmd != t_cmd) bad("resets, READY or answers differ from today's die");
        if (held && b_dn != 0) bad("a wire to a channel moves although the processor is held");
        for (int s = 0; s < 2; s++) begin
            automatic bit today = 0;                    // an answer for a register of today: the word counts only in the cycle of the acknowledge
            for (int k = 0; k < FAR; k++) if (a_cmd[s][k].aq_ack && !(rsp[s][k].aq_addr >= 12'h280 && rsp[s][k].aq_addr < 12'h300)) today = 1;
            if ({b_all[s].aon_rst_n, b_all[s].sb_rst_n} != {t_all[s].aon_rst_n, t_all[s].sb_rst_n}) bad("resets differ from today's die");
            if (today && b_all[s].aq_rdata != t_all[s].aq_rdata) bad("another answer to the host than today");
        end
    end

    // ------------------------------------------------------------ power
    task automatic power_up();
        logic [31:0] q;
        calm = 1; open = 0;
        por_n = 0; vdd_ok = 0; resetsb_n = 0; resetbd_n = 0; {l_run, l_fatal, l_tab, l_irq} = '0;
        settle(20); #1234 por_n = 1; vdd_ok = 1; settle(10); resetsb_n = 1;
        wait (aon_ok());
        settle(30); host(1, 12'h240, 1, q); settle(40);     // the voltages are ready while RESETBD_n is low: only then the channels start
        resetbd_n = 1;
        for (int n = 0; n < 100 && !(&ch_on); n++) settle(100);
        if (!(&ch_on)) bad("the channels do not start");
        l_run = '1; l_tab = '1; settle(50);
        calm = 0;
    endtask
    task automatic reset_sb();
        logic [31:0] q;
        calm = 1; open = 0;
        resetsb_n = 0; wait (!aon_ok()); settle(60);    // the channels go into reset first (hbf_rst)
        {l_run, l_fatal, l_tab, l_irq} = '0;
        may_trip = 0; may_lift = 0;
        resetsb_n = 1; wait (aon_ok()); settle(30); resetbd_n = 0; host(1, 12'h240, 1, q); settle(60); resetbd_n = 1;
        for (int n = 0; n < 100 && !(&ch_on); n++) settle(100);
        if (!(&ch_on)) bad("the channels do not start");
        l_run = '1; l_tab = '1; settle(50);
        calm = 0;
    endtask

    // ------------------------------------------------------------ images
    logic [31:0] w [WORDS];
    int          words;
    task automatic image(string name);
        for (int i = 0; i < WORDS; i++) w[i] = 0;
        $readmemh({dir, "/", name, ".hex"}, w);
        words = int'(w[1] / 4);
        if (words < 8 || words > WORDS) bad({"no image ", name});
    endtask
    task automatic download(input logic [3:0] exp, string what);
        logic [31:0] q;
        hwr(H_FWS, 4 * words);
        for (int i = 0; i < words; i++) hwr(H_FWD, w[i]);
        hwr(H_FWC, 0);
        do hrd(H_FWR, q); while (q[3:0] == 3);
        want({what, ": result of the download"}, {28'd0, q[3:0]}, {28'd0, exp});
    endtask
    localparam logic [31:0] SAYS = 32'h00FF_0000, V1 = 32'h0001_0001, V2 = 32'h0002_0002;
    task automatic is_running(string what, logic [31:0] version);
        logic [15:0] ans; logic [31:0] d;
        command(1, 0, ans, d);
        want({what, ": answer to the ping"}, 32'(ans), 1); want({what, ": version"}, d, version);
    endtask

    // ------------------------------------------------------------ what happens
    initial begin $assertoff; #150ns $asserton; end     // resets are levels in silicon, but edges in a simulator
    initial begin
        logic [31:0] q, d; logic [15:0] ans; int t, n0;
        void'($value$plusargs("dir=%s", dir));
        void'($value$plusargs("part=%d", part));
        strap = 4'b0000;
        power_up();
        at_op = "held";
        for (int i = 0; i < 32; i++) begin hrd(5'(i), q); want($sformatf("offset %h, never started", 12'h280 + 4 * i), q, 0); end
        settle(3000);

        if (part <= 1) begin
            at_op = "ROM";                                  // it comes up without an image and serves the host
            held = 0;
            n0 = cyc;
            hwr(H_CTL, 1);
            until_sts("ROM", SAYS | 1, 32'h0001_0001, 200_000, t);
            is_running("ROM", 32'h524F_0001);
            $display("the ROM speaks %0.1f us after its start and answers its first command after %0.1f us, when it has checked itself", us(t), us(cyc - n0));
            hwant("still its first start", H_STS, 32'h0000_000C, 0);
            for (int c = 0; c < NCH; c++) begin command(2, 32'h0040_0380 + (c << 18), ans, d); want($sformatf("register 0x380 of channel %0d", c), {d[31:8], ans[7:0]}, {4'h5, 8'(c), 12'h003, 8'h01}); end
            command(32'h4003_F803, 32'h1357_9BDF, ans, d); want("a write without permission", 32'(ans), 32'h8002);
            for (int c = 0; c < NCH; c++) want("nothing is written", scratch[c], 32'hC0DE_0000 | c);
            open = 1; hwr(H_CTL, 9);
            for (int c = 0; c < NCH; c++) begin command(32'h4003_F803 + (c << 26), 32'h1357_9B00 + c, ans, d); want("a write with permission", 32'(ans), 1); settle(20); want($sformatf("scratch word of channel %0d", c), scratch[c], 32'h1357_9B00 + c); end
            command(4, 32'h1F, ans, d); want("self test of the ROM with the wires", {d[15:0], ans}, 1);
            for (int c = 0; c < NCH; c++) want("the self test leaves the word of the host", scratch[c], 32'h1357_9B00 + c);
            hwr(H_CTL, 1); settle(10); open = 0;

            at_op = "damaged images";
            for (int i = 0; i < 4; i++) begin
                automatic int k = i == 0 ? 0 : i == 1 ? 1 : rnd(2, 700);
                image("v1");
                k = k % words; w[k] ^= 32'd1 << rnd(0, 31);
                download(k == 0 ? 11 : k == 1 ? 12 : 13, $sformatf("one bit of word %0d", k));
            end
            hwr(H_CTL, 5);
            settle(100);
            until_sts("ROM again after damaged images", SAYS | 1, 32'h0001_0001, 200_000, t);
            is_running("still the ROM", 32'h524F_0001);

            at_op = "good image";
            image("v1"); download(1, "v1");
            is_running("the ROM runs on until the next start", 32'h524F_0001);
            hwr(H_CTL, 5); settle(100);
            until_sts("v1 has confirmed itself", SAYS | 32'h41, 32'h0011_0041, 400_000, t);
            $display("v1 runs and has confirmed itself %0.1f us after the start", us(t));
            hwant("started by the host, not by the watchdog", H_STS, 32'h0000_000C, 4);
            is_running("v1", V1);
            hwant("no start without a confirmation", H_STS, 32'h0000_FF00, 0);

            at_op = "damaged image beside a good one";
            image("v2"); w[rnd(2, words - 1)] ^= 32'd1 << rnd(0, 31); download(13, "damaged v2");
            hwr(H_CTL, 5); settle(100);
            until_sts("v1 again", SAYS | 32'h41, 32'h0011_0041, 400_000, t);
            is_running("the old image after a damaged one", V1);

            at_op = "new image";
            image("v2"); download(1, "v2");
            is_running("v1 runs on until the next start", V1);
            hwr(H_CTL, 5); settle(100);
            until_sts("v2 has confirmed itself", SAYS | 32'h41, 32'h0011_0041, 400_000, t);
            is_running("v2", V2);

            at_op = "events of the channels";
            command(5, 32'hFFFF_FFFF, ans, d); n0 = int'(d);
            for (int c = 0; c < NCH; c++) begin l_irq[c] = 1; settle(rnd(300, 3000)); l_irq[c] = 0; settle(rnd(300, 1500)); end
            settle(30_000);
            command(5, 32'hFFFF_FFFF, ans, d);
            begin
                automatic logic [NCH-1:0] got = '0; automatic int other = 0; logic [31:0] e;
                for (int i = n0; i < int'(d); i++) begin command(5, 4 * (i % 64) + 1, ans, e); if (e[31:24] == 5) begin if (got[e[19:16]]) other++; got[e[19:16]] = 1; end else other++; end
                want("interrupts of all channels in the log", 32'(got), 32'hFFFF >> (16 - NCH));
                if (other != 0) bad($sformatf("%0d entries that nobody has caused", other));
            end
            l_fatal[5] = 1; settle(20_000); hrd(5'(H_TEL + 2), q); want("fatal channel in the word for the host", q, 32'h0020_0000 | 32'hFFFF >> (16 - NCH)); l_fatal[5] = 0;

        end
        if (part > 1) begin                            // the other windows begin with an image in use, loaded while the core was still held
            at_op = "first image";
            image("v2"); download(1, "v2 while the core is held");
            held = 0; hwr(H_CTL, 1); settle(100);
            until_sts("v2 has confirmed itself", SAYS | 32'h41, 32'h0011_0041, 400_000, t);
            is_running("v2", V2);
            command(4, 32'h0F, ans, d); want("self test of the image", {d[15:0], ans}, 1);
            for (int c = 0; c < NCH; c++) scratch[c] = 32'h1357_9B00 + c;
        end
        if (part == 0 || part == 2) begin
            at_op = "image that hangs";
            for (int i = 0; i < 3; i++) begin
                image(i == 0 ? "img_hang" : i == 1 ? "img_trap" : "img_late");
                download(1, "bad image");
                n0 = cyc;
                hwr(H_CTL, 5); settle(200);
                if (i == 2) begin                           // it says that it works: it stays, but the watchdog starts it again and again, and the host sees it
                    until_sts("late", SAYS | 32'h40, 32'h0099_0040, 400_000, t);
                    t = cyc;
                    do begin settle(2000); hrd(H_STS, q); end while (q[15:12] < 2 && cyc - t < 600_000);
                    if (q[15:12] < 2) bad($sformatf("the host cannot see that the watchdog bites, H_STS %h", q));
                    hwr(H_CTL, 7); settle(100);             // it confirms itself with every start, so only the host can take it away: over the ROM
                    until_sts("ROM beside an image that hangs", SAYS | 1, 32'h0001_0001, 200_000, t);
                    command(32'h0000_6C03, 32'h0000_0BAD, ans, d); want("the host throws the image away", 32'(ans), 1);
                    hwr(H_CTL, 5); settle(200);
                end
                until_sts("the old image is back", SAYS | 32'h41, 32'h0011_0041, 1_200_000, t);
                $display("bad image %0d: the old one is back %0.2f ms after the start of the new one (watchdog %0d cycles)", i, us(cyc - n0) / 1000, WD_START);
                is_running("old image after a bad one", V2);
            end

        end
        if (part == 0 || part == 3) begin
            at_op = "heat";
            for (int i = 0; i < NTS; i++) ts[i] = {2'b01, 8'd100};
            settle(1000); want("hottest core die to the channels", 32'(tj_aon), 100);
            fork begin : turning forever begin settle(2000); for (int i = 0; i < NTS; i++) if (i != 11 || at_op != "silent") ts[i][9] = !ts[i][9]; end end join_none
            may_trip = 1; n0 = cyc;
            ts[7][7:0] = 8'd214;                            // 107 C
            t = 0; while (tj_aon != 214 && t < 2000) begin t++; settle(1); end
            $display("a hot core die reaches the channels after %0.2f us", us(cyc - n0));
            if (t >= 2000) bad("the channels do not see the hot core die");
            while (!cattrip && cyc - n0 < 30_000) settle(1);
            if (!cattrip) bad("the program does not raise CATTRIP");
            $display("CATTRIP by the program after %0.2f us (one round: 5,000 cycles)", us(cyc - n0));
            hwant("the host sees why", H_STS, 32'h20, 32'h20);
            ts[7][7:0] = 8'd100;
            settle(2000);
            at_op = "silent"; n0 = cyc;
            do begin hrd(H_STS, q); settle(500); end while (!q[4] && cyc - n0 < 4 * LIFE);
            if (!q[4]) bad("a silent sensor is not told"); else $display("a silent sensor is told after %0.2f ms (LIFE %0d cycles)", us(cyc - n0) / 1000, LIFE);

            at_op = "wild image";
            image("img_wild"); download(1, "wild");
            may_lift = 1;
            hwr(H_CTL, 5); settle(200);
            n0 = 0; for (int c = 0; c < NCH; c++) n0 += reads[c];
            until_sts("wild", SAYS, 32'h0066_0000, 100_000, t);
            settle(150_000);
            t = 0; for (int c = 0; c < NCH; c++) begin t += reads[c]; if (reads[c] < 10) bad($sformatf("the wild program has not met channel %0d", c)); end
            n_wild = t - n0;
            for (int c = 0; c < NCH; c++) want("scratch word behind the wild program", scratch[c], 32'h1357_9B00 + c);
            hwr(H_CTL, 0); settle(30); may_lift = 0; may_trip = 0;
            at_op = "stopped"; settle(2000);
            hwr(H_CTL, 1); settle(100);                     // tries without a confirmation: the wild one goes, the old one comes back
            may_lift = 1; may_trip = 1;
            repeat (3) begin hwr(H_CTL, 5); settle(300); end
            until_sts("the old image after the wild one", SAYS | 32'h41, 32'h0011_0041, 1_200_000, t);
            is_running("old image after the wild one", V2);

            at_op = "RESETSB_n";
            reset_sb(); held = 1; settle(5000);
            hwant("held again after RESETSB_n", H_CTL, '1, 0);
            held = 0; hwr(H_CTL, 1); settle(100);
            until_sts("the image is still there", SAYS | 32'h41, 32'h0011_0041, 400_000, t);
            is_running("after RESETSB_n", V2);
            strap = 4'b0001; reset_sb();                    // STRAP[0]: it starts by itself
            until_sts("started by its strap", SAYS | 32'h41, 32'h0011_0041, 400_000, t);
            hwant("strap", H_STS, 32'h0F00_0000, 32'h0100_0000);

            at_op = "power";
            held = 1; strap = 0;
            for (int i = 0; i < NTS; i++) ts[i][8] = 0;
            disable fork;
            power_up(); held = 0;
            hwr(H_CTL, 1); settle(100);
            until_sts("ROM after a loss of power", SAYS | 1, 32'h0001_0001, 200_000, t);
            is_running("ROM after a loss of power", 32'h524F_0001);

        end
        $display("%0d edges compared with today's always-on part; %0d reads of the host in the channels, longest %0d cycles of lclk; %0d reads by the wild program, %0d writes of programs, all allowed",
                 n_twin, n_hosts, host_longest, n_wild, n_wr);
        if (n_err == 0) $display("PASSED"); else $display("FAILED: %0d", n_err);
        $finish;
    end
endmodule
`default_nettype wire
