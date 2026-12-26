// tb_mcu_mid: hbf_mcu_mid (everything of the processor of the base die that is a circuit) between two real hbf_die_aon: one behind it, as in the die, and
// beside it one of today, without a processor. The bench is the host (always-on registers, over any of the 16 channels), the program (register bus,
// reads of its image), the memories, the sensors, and the channels with their real ends of the wires (hbf_mcu_ch).
//
// Reference: the headers of hbf_mcu_mid, hbf_mcu_pkg, hbf_mcu_fw and hbf_mcu_heat, and the specification, 8.8 (download) and l. 812 to 818 (heat).
// What must hold in every cycle, whatever happens around it:
//   I1  CATTRIP is never lower than that of today's die; as long as the program has not asked for it, it is the same
//   I2  the channels never see less than tj, and never more than the largest of tj, the sensors of the last rounds and what the program has added
//   I3  before the first access of the program the wires to the channels rest, and all outputs are those of today's die but the words of 0x280 to 0x2FF
//   I4  what the core reads of its image does not change while it runs
//   I5  no write of the program reaches a channel unless the host has opened the lock; one that is under way when it closes comes whole or not at all
//   I6  an image that is called good is whole: magic, length, CRC (own calculation, byte by byte)
`timescale 1ps/1ps
`default_nettype none
module tb_mcu_mid
    import hbf_die_pkg::*;
    import hbf_mcu_pkg::*;
#(
    parameter int NCH = 16, BANK_LG = 9, LIMIT = 300, LIFE = 3000, NTS = 16
);
    localparam int FAR = 8, LEFT = NCH / 2, AW = BANK_LG - 2, WORDS = 1 << AW;
    localparam logic [31:0] MAGIC = 32'h5746_4248;
    localparam int OLD = 4 * 8 * NTS + 60;
    int unsigned ops = 400, n_err = 0, n_twin = 0, n_good = 0, n_bad = 0, n_frames = 0, n_img = 0, n_reset = 0, n_deny = 0, n_wr = 0, n_heat = 0, n_ev = 0, n_silent = 0, n_starts = 0, n_dip = 0, n_cut = 0, n_kept = 0;
    int unsigned kinds [20];
    string       at_op = "start", only = "";            // +only=<name>: nothing but operations of this kind
    bit first_only = 0;                                 // +stop: the first error ends it, for planted faults
    initial first_only = $test$plusargs("stop");
    bit begun = 0;                                      // before the first power-up flip-flops hold random values
    task automatic bad(string what);
        if (!begun) return;
        n_err++;
        if (n_err <= 12) $display("%0t WRONG (%s): %s", $time, at_op, what);
        if (first_only) begin $display("FAILED: 1"); $finish; end
    endtask
    task automatic want(string what, logic [31:0] got, logic [31:0] exp);
        if (got !== exp) bad($sformatf("%s is %h, should be %h", what, got, exp));
    endtask
    function automatic int rnd(int lo, int hi); return $urandom_range(hi, lo); endfunction
    function automatic bit one_in(int n); return $urandom_range(n - 1) == 0; endfunction

    // ------------------------------------------------------------ clocks, pins
    logic clk = 0;
    int   half;
    initial begin half = rnd(2500, 5000); forever #(half) clk = !clk; end
    logic [1:0] base = '0;                              // two clocks for all channels
    for (genvar k = 0; k < 2; k++) begin : bk
        initial begin automatic int h = rnd(700, 2100); #(k + 1); forever #(h) base[k] = !base[k]; end
    end
    logic             por_n = 0, vdd_ok = 0, resetsb_n = 0, resetbd_n = 0;
    logic [3:0]       strap = 0;
    logic [7:0]       tj = 60;
    logic [NTS-1:0][9:0] ts = '0;

    always @(posedge por_n) begun = 1;
    // ------------------------------------------------------------ the two dies
    all_t [1:0]          a_all, b_all, t_all;
    cmd_t [1:0][FAR-1:0] a_cmd, t_cmd;
    rsp_t [1:0][FAR-1:0] rsp;
    logic [1:0][FAR-1:0] b_dn, b_up;
    logic [7:0]          tj_aon;
    logic                ready, cattrip_aon, cattrip, ready_t, cattrip_t;
    logic [1:0]          range, range_t;
    logic                core_rst_n, hang = 0;
    logic [15:0]         core_strap;
    logic [5:0]          irq;
    logic                reg_valid = 0, reg_ready, reg_write = 0;
    logic [23:0]         reg_addr = 0;
    logic [31:0]         reg_wdata = 0, reg_rdata;
    logic [3:0]          reg_strb = '1;
    logic                c_ce = 0, c_we = 0;
    logic [AW-1:0]       c_a = 0;
    logic [31:0]         c_q;
    logic [1:0]          m_ce, m_we;
    logic [1:0][3:0]     m_be;
    logic [1:0][AW-1:0]  m_a;
    logic [1:0][31:0]    m_d, m_q;
    hbf_die_aon #(.NCH(NCH), .LEFT(LEFT), .FAR(FAR), .T_ANSWER(40), .T_DRAIN(300), .BOOT_LIMIT(3000)) u_aon (.clk, .por_n, .vdd_ok, .resetsb_n, .resetbd_n,
        .strap, .chipid(3'd2), .tj(tj_aon), .ready, .cattrip(cattrip_aon), .temp_range(range),
        .l_all(a_all[0]), .l_cmd(a_cmd[0]), .l_rsp(rsp[0]), .r_all(a_all[1]), .r_cmd(a_cmd[1]), .r_rsp(rsp[1]));
    hbf_die_aon #(.NCH(NCH), .LEFT(LEFT), .FAR(FAR), .T_ANSWER(40), .T_DRAIN(300), .BOOT_LIMIT(3000)) u_today (.clk, .por_n, .vdd_ok, .resetsb_n, .resetbd_n,
        .strap, .chipid(3'd2), .tj, .ready(ready_t), .cattrip(cattrip_t), .temp_range(range_t),
        .l_all(t_all[0]), .l_cmd(t_cmd[0]), .l_rsp(rsp[0]), .r_all(t_all[1]), .r_cmd(t_cmd[1]), .r_rsp(rsp[1]));
    hbf_mcu_mid #(.NCH(NCH), .LEFT(LEFT), .FAR(FAR), .NTS(NTS), .BANK_LG(BANK_LG), .LIMIT(LIMIT), .LIFE(LIFE)) dut (.clk, .por_n, .vdd_ok, .strap, .tj, .tj_aon, .ts,
        .ready, .cattrip_aon, .cattrip, .temp_range(range), .a_all, .b_all, .a_cmd, .b_rsp(rsp), .b_dn, .b_up, .core_rst_n, .hang, .core_strap, .irq,
        .reg_valid, .reg_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata,
        .c_ce, .c_we, .c_be(4'hF), .c_a, .c_d(32'hDEAD_0000 | 32'(c_a)), .c_q, .m_ce, .m_we, .m_be, .m_a, .m_d, .m_q);

    // ------------------------------------------------------------ memories of the images: one port, data one cycle after the address
    logic [31:0] mem [2][WORDS];
    always @(posedge clk) for (int b = 0; b < 2; b++) if (m_ce[b]) begin
        if (!m_we[b]) m_q[b] <= mem[b][m_a[b]];
        for (int i = 0; i < 4; i++) if (m_we[b] && m_be[b][i]) mem[b][m_a[b]][8*i +: 8] <= m_d[b][8*i +: 8];
    end
    always @(negedge vdd_ok or negedge por_n) for (int b = 0; b < 2; b++) for (int i = 0; i < WORDS; i++) mem[b][i] <= $urandom();    // lost

    function automatic logic [31:0] crc(input logic [31:0] w [WORDS], input int n);      // the CRC-32 of zlib, byte by byte
        logic [31:0] c = '1;
        for (int i = 0; i < 4 * n; i++) begin
            c[7:0] ^= w[i / 4][8 * (i % 4) +: 8];
            repeat (8) c = c[0] ? (c >> 1) ^ 32'hEDB8_8320 : c >> 1;
        end
        return ~c;
    endfunction
    function automatic bit whole(int b);
        automatic int n = int'(mem[b][1] / 4);
        return mem[b][0] == MAGIC && mem[b][1][1:0] == 0 && mem[b][1] >= 32 && mem[b][1] <= 4 * WORDS && crc(mem[b], n - 1) == mem[b][n - 1];
    endfunction

    // ------------------------------------------------------------ channels
    logic [NCH-1:0] lclk = '0, l_run = '0, l_fatal = '0, l_stop = '0, l_tab = '0, l_trip = '0, l_light = '0, l_shut = '0, l_irq = '0, l_rq = '0, dead = '0;
    logic [NCH-1:0] ch_on, m_exec;                      // m_exec turns with every access of the program that is executed
    logic [NCH-1:0] m_we_q;
    int             m_count [NCH];
    logic [19:0]    m_last [NCH];
    logic [31:0]    m_data [NCH];
    bit             turning = 0;                        // the host turns the lock while a write is under way
    // host over the sideband of a channel
    logic [NCH-1:0]       h_req = '0, h_we = '0, h_done;
    logic [NCH-1:0][11:0] h_a = '0;
    logic [NCH-1:0][31:0] h_d = '0, h_q;
    logic                 calm = 1;                     // no background traffic
    bit                   f_req [NCH], f_we [NCH], f_ok [NCH];      // what host() wants; the process of the channel does it, in its own clock
    logic [11:0]          f_a [NCH];
    logic [31:0]          f_d [NCH], f_q [NCH];
    for (genvar c = 0; c < NCH; c++) begin : ch
        localparam int S = c < LEFT ? 0 : 1, K = c < LEFT ? LEFT - 1 - c : c - LEFT;
        always @(base[c % 2]) lclk[c] = base[c % 2];
        cmd_t cmd;
        assign cmd = a_cmd[S][K];
        logic rst_sb_n, s_on, aon;
        assign aon = b_all[S].aon_rst_n;
        hbf_sync_rst u_r (.clk(lclk[c]), .arst_n(aon), .srst_n(1'b1), .rst_n(rst_sb_n));
        hbf_sync     u_o (.clk(lclk[c]), .rst_n(rst_sb_n), .d(cmd.ch_on), .q(s_on));
        assign ch_on[c] = cmd.ch_on;
        // always-on registers
        logic        aqv, aqw;
        logic [11:0] aqa;
        logic [31:0] aqd;
        hbf_sync_req #(.QW(45), .AW(32)) u_aq (.s_clk(lclk[c]), .s_rst_n(rst_sb_n), .s_valid(h_req[c]), .s_q({h_we[c], h_a[c], h_d[c]}), .s_done(h_done[c]), .s_a(h_q[c]),
            .d_clk(clk), .d_rst_n(aon), .d_valid(aqv), .d_q({aqw, aqa, aqd}), .d_ack(cmd.aq_ack), .d_a(b_all[S].aq_rdata));
        assign rsp[S][K] = '{rq_valid: l_rq[c], rq_type: 2'b10, quiet: 1'b1, part_rst_n: {cmd.ch_rst_n, cmd.link_rst_n, cmd.adp_rst_n}, aq_valid: aqv, aq_we: aqw, aq_addr: aqa,
                             aq_wdata: aqd, run: l_run[c], fatal: l_fatal[c], stopped: l_stop[c], tables_ok: l_tab[c], awake: cmd.ch_rst_n, cattrip: l_trip[c],
                             light: l_light[c], shutdown: l_shut[c]};
        // registers, through the wires; the answer tells the address, so a wrong channel or address is seen
        logic        sv, sa = 0, sw, se = 0;
        logic [19:0] sadr;
        logic [31:0] sd, sq = 0;
        int          n = 0;
        hbf_mcu_ch #(.CSR_LIMIT(600)) u_end (.refclk(clk), .aon_rst_n(aon), .dn(b_dn[S][K]), .up(b_up[S][K]), .lclk(lclk[c]), .rst_n(rst_sb_n), .ch_on(s_on), .irq(l_irq[c]),
            .h_valid(1'b0), .h_ack(), .h_we(1'b0), .h_mmio(1'b0), .h_addr('0), .h_wdata('0), .h_rdata(), .h_err(), .sb_valid(sv), .sb_ack(sa), .sb_we(sw), .sb_mmio(),
            .sb_addr(sadr), .sb_wdata(sd), .sb_rdata(sq), .sb_err(se));
        initial begin m_exec[c] = 0; m_count[c] = 0; f_req[c] = 0; end
        always @(posedge lclk[c]) begin
            sa <= 0;
            if (!sv || sa || !rst_sb_n) n <= rnd(1, 9);
            else if (n != 0) n <= n - 1;
            else if (!dead[c] && s_on) begin
                sa <= 1;
                se <= sadr[11:8] == 4'd5;
                sq <= sw || sadr[11:8] == 4'd5 ? '0 : {12'(c + 1), sadr};
                m_count[c]++;
                m_last[c]  = sadr;
                m_data[c]  = sd;
                m_we_q[c]  = sw;
                m_exec[c]  = !m_exec[c];
                if (sw && !m_open && !turning && por_n) begin
                    bad($sformatf("I5: a write of the program at channel %0d, register %h, although the host has not allowed it", c, sadr));
                end
            end
        end
        // The host: what host() wants, otherwise registers of today at any time, over all channels at once
        initial begin
            automatic int idle = 5;
            automatic bit mine;
            #1;
            forever begin
                @(posedge lclk[c]);
                idle--;
                mine = f_req[c];
                if (mine || idle < 0 && !calm && rst_sb_n) begin
                    if (aon_ok()) begin
                        h_we[c]  <= mine ? f_we[c] : one_in(4);
                        h_a[c]   <= mine ? f_a[c] : 12'(one_in(2) ? 12'h244 + 4 * rnd(0, 6) : 4 * rnd(0, 159));    // 0x000 to 0x27C
                        h_d[c]   <= mine ? f_d[c] : 32'($urandom()) | 32'd1;                                       // the voltages stay ready
                        h_req[c] <= 1;
                        do @(posedge lclk[c]); while (!h_done[c] && aon_ok());
                        f_ok[c]  = h_done[c] && aon_ok();
                        f_q[c]   = h_q[c];
                        h_req[c] <= 0;
                    end else f_ok[c] = 0;
                    if (mine) f_req[c] = 0;
                    idle = rnd(5, 400);
                end
            end
        end
    end
    // not used by channels that do not exist
    for (genvar k = 0; k < FAR; k++) begin : none
        if (k >= LEFT) begin : l assign rsp[0][k] = '0; assign b_up[0][k] = 1'b0; end
        if (k >= NCH - LEFT) begin : r assign rsp[1][k] = '0; assign b_up[1][k] = 1'b0; end
    end

    // One access of the host. ok = 0: a reset came in between
    task automatic host(input logic we, input logic [11:0] a, input logic [31:0] d, output logic [31:0] q, output bit ok, input int over = -1);
        automatic int c = over < 0 ? rnd(0, NCH - 1) : over;
        while (f_req[c]) @(posedge clk);
        f_we[c] = we; f_a[c] = a; f_d[c] = d; f_req[c] = 1;
        while (f_req[c]) @(posedge clk);
        ok = f_ok[c]; q = ok ? f_q[c] : 'x;
        #(rnd(1, 2 * half - 1));                        // the next step at any time of the cycle
    endtask
    function automatic bit aon_ok(); return a_all[0].aon_rst_n; endfunction
    task automatic hwr(input logic [4:0] n, input logic [31:0] d); logic [31:0] q; bit ok; host(1, {5'b00101, n, 2'b00}, d, q, ok); endtask
    task automatic hrd(input logic [4:0] n, output logic [31:0] q); bit ok; host(0, {5'b00101, n, 2'b00}, $urandom(), q, ok); endtask

    // ------------------------------------------------------------ program: register bus. ok = 0: the core was reset before the answer
    bit used = 0;                                       // the program has spoken to a channel since the last RESETSB_n
    task automatic bus(input logic we, input logic [23:0] a, input logic [31:0] d, output logic [31:0] q, output bit ok, input logic [3:0] strb = '1);
        automatic int t = 0;
        ok = 0; q = 'x;
        @(posedge clk);
        if (!core_rst_n) return;
        reg_valid <= 1; reg_write <= we; reg_addr <= a; reg_wdata <= d; reg_strb <= strb;
        if (a[23:22] == 2'b01) used = 1;
        forever begin
            @(posedge clk);
            if (!core_rst_n) return;                    // reg_valid falls with the reset, below
            if (reg_ready) begin q = reg_rdata; ok = 1; reg_valid <= 0; reg_addr <= 24'($urandom()); reg_wdata <= $urandom(); reg_write <= 1'($urandom()); return; end
            t++;
            if (t > LIMIT + 120) begin bad($sformatf("an access of the program to %h without an end", a)); reg_valid <= 0; return; end
        end
    endtask
    always @(negedge core_rst_n) begin reg_valid <= 0; c_ce <= 0; end
    task automatic pwr(input logic [23:0] a, input logic [31:0] d); logic [31:0] q; bit ok; bus(1, a, d, q, ok); endtask
    task automatic prd(input logic [23:0] a, output logic [31:0] q); bit ok; bus(0, a, $urandom(), q, ok); endtask
    task automatic pwant(string what, logic [23:0] a, logic [31:0] exp); logic [31:0] q; bit ok; bus(0, a, 0, q, ok); if (ok) want(what, q, exp); else bad("the core stands still"); endtask

    // I4: reads of the image, all the time
    logic [31:0] seen [WORDS];
    logic [WORDS-1:0] known = '0;
    logic        look = 0;
    bit          tidy = 0;                              // no writes of the core into its image for a while
    bit          write_now = 0;                         // but one now
    bit          blind = 0;                             // the debugger is writing: the image may change for a moment
    logic [AW-1:0] look_a;
    always @(posedge clk) begin
        look   <= c_ce && !c_we && core_rst_n;
        look_a <= c_a;
        if (!core_rst_n || blind) begin known <= '0; look <= 0; end
        else if (look) begin
            n_img++;
            if (known[look_a] && seen[look_a] != c_q && since_dip > 7) bad($sformatf("I4: word %0d of the image has changed from %h to %h while the core runs", look_a, seen[look_a], c_q));
            seen[look_a]  <= c_q;
            known[look_a] <= 1;
        end
        c_ce <= core_rst_n && (write_now || one_in(2));
        c_we <= write_now || !tidy && one_in(64) && !m_strap[2];    // FW_DBG: then the debugger may change the image
        write_now = 0;
        c_a  <= AW'(one_in(3) ? rnd(0, 3) : rnd(0, WORDS - 1));
    end

    // ------------------------------------------------------------ in every cycle
    logic       started = 0, want_trip = 0;             // since RESETSB_n: the core has run; the program has asked for CATTRIP
    logic       ready_q = 0;
    int         since_dip = 1000;                       // cycles since the supplies went: until the core stands still it may read what it likes
    int         lift_max = 0;                           // the largest value that the program can have added since it was stopped
    int         ts_max = 0;
    int         cyc = 0;
    logic [8:0] ts_was [NTS];                           // sensors: in the last cycle, and what they have shown before with the cycle in which that ended
    int         ts_v [NTS][8], ts_end [NTS][8];
    initial for (int i = 0; i < NTS; i++) begin ts_was[i] = '0; for (int k = 0; k < 8; k++) begin ts_v[i][k] = 0; ts_end[i][k] = -1000000; end end
    always @(negedge vdd_ok or negedge por_n) since_dip = 0;
    always @(posedge clk) begin
        ready_q <= ready;
        since_dip++;
        if (!aon_ok()) begin started <= 0; used = 0; want_trip = 0; lift_max = 0; end
        else if (core_rst_n) started <= 1;
        // sensors: the largest value of the last four rounds of 8 cycles per sensor; a value that has just changed may need that long to get to the end
        ts_max = 0;
        cyc++;
        for (int i = 0; i < NTS; i++) begin
            if (ts[i][8:0] !== ts_was[i]) begin
                for (int k = 7; k > 0; k--) begin ts_v[i][k] = ts_v[i][k-1]; ts_end[i][k] = ts_end[i][k-1]; end
                ts_v[i][0] = ts_was[i][8] ? int'(ts_was[i][7:0]) : 0; ts_end[i][0] = cyc; ts_was[i] = ts[i][8:0];
            end
            if (ts[i][8] && int'(ts[i][7:0]) > ts_max) ts_max = int'(ts[i][7:0]);
            for (int k = 0; k < 8; k++) if (cyc - ts_end[i][k] <= OLD && ts_v[i][k] > ts_max) ts_max = ts_v[i][k];
        end
    end
    // Both edges: what goes to the channels changes with the falling one
    always @(clk) if (por_n) begin
        #200;
        n_twin++;
        if (cattrip < cattrip_t) bad("I1: CATTRIP lower than in today's die");
        if (cattrip != cattrip_t && !want_trip) bad("I1: CATTRIP differs although the program has not asked for it");
        if (cattrip && !cattrip_t && !ready && !ready_q) bad("I1: CATTRIP of the program before READY");      // 7.4: low until the start is over
        if (tj_aon < tj) bad("I2: the channels see less than tj");
        if (int'(tj_aon) > (int'(tj) > ts_max ? (int'(tj) > lift_max ? int'(tj) : lift_max) : ts_max > lift_max ? ts_max : lift_max)) bad($sformatf("I2: the channels see %0d, tj is %0d, sensors %0d, lift %0d", tj_aon, tj, ts_max, lift_max));
        if (!used && b_dn != 0) bad("I3: a wire to a channel moves although the program has not spoken to any");
`ifndef HBF_CDC_RANDOM
        if ({ready, range} != {ready_t, range_t}) bad("a pin differs from today's die");
        if (a_cmd != t_cmd) bad("the control of the channels differs from today's die");
        for (int s = 0; s < 2; s++) begin
            automatic bit today = 0;                    // an answer for a register of today: the word counts only in the cycle of the acknowledge
            for (int k = 0; k < FAR; k++) if (a_cmd[s][k].aq_ack && !(rsp[s][k].aq_addr >= 12'h280 && rsp[s][k].aq_addr < 12'h300)) today = 1;
            if ({b_all[s].aon_rst_n, b_all[s].sb_rst_n, b_all[s].refclk} != {t_all[s].aon_rst_n, t_all[s].sb_rst_n, t_all[s].refclk}) bad("resets or clock differ from today's die");
            if (today && b_all[s].aq_rdata != t_all[s].aq_rdata) bad("I3: another answer to the host than today");
        end
`endif
    end
    // I6
    always @(posedge clk) if (por_n && since_dip > 7 && one_in(50)) begin
        for (int b = 0; b < 2; b++) if (!blind && dut.fwr[4 + b] && !whole(b)) bad($sformatf("I6: image %0d is called good and is not", b));
    end

    // ------------------------------------------------------------ sensors: each value stands for more than 64 cycles, turns bit 9
    logic [NTS-1:0] mute = '0;                          // these do not turn any more
    logic           hold = 0;                           // values stand still, they only turn
    int             last_turn [NTS];
    int             now = 0;
    always @(posedge clk) now <= now + 1;
    for (genvar i = 0; i < NTS; i++) begin : sensor
        initial begin
            last_turn[i] = 0;
            forever begin
                #(rnd(200, 1400) * 2 * half + rnd(0, 9999));
                if (ts[i][8] && !mute[i]) begin
                    ts[i] = {!ts[i][9], 1'b1, hold ? ts[i][7:0] : 8'(rnd(20, 120))};
                    last_turn[i] = now;
                end
            end
        end
    end

    // ------------------------------------------------------------ state as it should be
    bit         m_go = 0, m_rom = 0, m_open = 0;
    logic [3:0] m_strap = 0;                            // as it was taken over
    int         m_act = 0, m_next = 0;                  // images: in use, next start
    int         m_bites = 0, m_tries = 0;
    bit         m_sure = 0;                             // the image in use has confirmed itself
    bit         m_told = 0;                             // the program has written 0x068 since RESETSB_n: until then its words read as 0
    bit         early = 0;                              // the program asks for CATTRIP before the channels are up
    int         dip = 1;                                // shortest dip of the supplies in ps: hbf_die_aon says that none is too short
    bit [1:0]   m_good = 0;
    logic [31:0] w [WORDS];                             // the image that is being sent
    logic [31:0] cur [WORDS];                           // the image in use, if it is good
    int         cur_n = 0;
    logic [31:0] nxt [WORDS];
    int         nxt_n = 0;

    task automatic settle(int n = 40); repeat (n) @(posedge clk); endtask
    task automatic swap();                              // the core has been in reset
        if (m_next != m_act) begin m_act = m_next; cur = nxt; cur_n = nxt_n; m_sure = 0; end
    endtask
    task automatic check_state(string when);
        logic [31:0] q;
        hrd(H_CTL, q); want({when, ": H_CTL"}, q, {28'd0, m_open, 1'b0, m_rom, m_go});
        hrd(H_FWR, q); want({when, ": images"}, {24'd0, q[7:4], 4'd0}, {24'd0, 1'(m_next), 1'(m_act), m_good, 4'd0});
        if (m_good[m_act] && core_rst_n) begin          // the core sees the good image, whole
            for (int i = 0; i < cur_n; i++) if (mem[m_act][i] != cur[i]) begin bad($sformatf("%s: word %0d of the image in use is not that of the last good download", when, i)); break; end
        end
    endtask

    // ------------------------------------------------------------ power
    task automatic all_channels_up();
        logic [31:0] q; bit ok;
        resetbd_n = 0;                                  // it has to be low while the voltages are ready (hbf_rst)
        host(1, 12'h240, 1, q, ok);
        settle(40);
        resetbd_n = 1;
        for (int n = 0; n < 40; n++) begin
            settle(100);
            if (&ch_on) begin l_run = '1; l_tab = '1; settle(20); return; end
        end
        bad("the channels do not start");
    endtask
    task automatic power_up();
        calm = 1;
        por_n = 0; vdd_ok = 0; resetsb_n = 0; resetbd_n = 0;
        {l_run, l_fatal, l_stop, l_tab, l_trip, l_light, l_shut, l_irq, l_rq, dead} = '0;
        settle(20);
        #(rnd(1, 9999)) por_n = 1; vdd_ok = 1;
        settle(10);
        resetsb_n = 1;
        m_strap = strap;
        wait (aon_ok());
        settle(30);
        resetbd_n = 1;
        m_good = 0; m_act = 0; m_next = 0;
        {m_rom, m_open, m_sure, m_told} = '0;
        m_go = strap[0];
        all_channels_up();
        calm = 0;
    endtask

    // ------------------------------------------------------------ download
    task automatic make(output int n);
        n = one_in(6) ? WORDS : one_in(6) ? 8 : rnd(8, WORDS);
        for (int i = 0; i < WORDS; i++) case (rnd(0, 7)) 0: w[i] = 32'h5555_5555; 1: w[i] = 32'hAAAA_AAAA; 2: w[i] = 0; 3: w[i] = '1; default: w[i] = $urandom(); endcase
        w[0] = MAGIC;
        w[1] = 4 * n;
        w[n-1] = crc(w, n - 1);
    endtask
    task automatic send(input int from, input int to);
        for (int i = from; i < to; i++) hwr(H_FWD, w[i]);
    endtask
    task automatic result(input logic [3:0] exp, input int n, string what);
        logic [31:0] q; int k = 0;
        do begin hrd(H_FWR, q); k++; end while (q[3:0] == 4'd3 && k < 2 * WORDS);
        want({"download, ", what}, {28'd0, q[3:0]}, {28'd0, exp});
        if (n >= 0) want({"words that have come, ", what}, {16'd0, q[31:16]}, n);
    endtask
    task automatic accepted(input int n);               // the image in w is the next one
        m_good[1 - m_act] = 1; m_next = 1 - m_act; nxt = w; nxt_n = n;
        n_good++;
        if (!core_rst_n) swap();
    endtask
    task automatic op_head();                           // every bit of the first two words of an image counts: magic word, length
        for (int b = 0; b < 64; b++) begin
            for (int i = 0; i < 8; i++) w[i] = $urandom();
            w[0] = MAGIC; w[1] = 32;
            w[b/32][b%32] ^= 1;
            w[7] = crc(w, 7);
            m_good[1 - m_act] = 0; m_next = m_act;
            hwr(H_FWS, 32); send(0, 8); hwr(H_FWC, 0); result(b < 32 ? 11 : 12, 8, $sformatf("bit %0d of word %0d is wrong", b % 32, b / 32)); n_bad++;
        end
    endtask
    task automatic download(int kind);
        int n, i, j; logic [31:0] q, x; bit again = 0;
        make(n);
        kinds[kind]++;
        // A download that begins takes a good one away that has never been started
        case (kind)
            7, 9: ;
            default: begin m_good[1 - m_act] = 0; m_next = m_act; end
        endcase
        case (kind)
            0, 1, 2: begin hwr(H_FWS, 4 * n); send(0, n); hwr(H_FWC, $urandom()); accepted(n); result(1, n, "good"); end
            3: begin                                    // one bit anywhere
                i = rnd(0, n - 1); w[i][rnd(0, 31)] ^= 1;
                hwr(H_FWS, 4 * n); send(0, n); hwr(H_FWC, 0); result(i == 0 ? 11 : i == 1 ? 12 : 13, n, $sformatf("one bit of word %0d", i)); n_bad++;
            end
            4: begin                                    // two words changed places
                do begin i = rnd(2, n - 1); j = rnd(2, n - 1); end while (w[i] == w[j]);
                x = w[i]; w[i] = w[j]; w[j] = x;
                hwr(H_FWS, 4 * n); send(0, n); hwr(H_FWC, 0); result(13, n, "two words changed"); n_bad++;
            end
            5: begin i = rnd(0, n - 1); hwr(H_FWS, 4 * n); send(0, i); hwr(H_FWC, 0); result(10, i, "too few words"); n_bad++; end
            6: begin                                    // what comes behind an error changes nothing any more
                hwr(H_FWS, 4 * n); send(0, n); hwr(H_FWD, $urandom()); result(9, n, "too many words"); n_bad++;
                repeat (rnd(0, 3)) hwr(one_in(2) ? H_FWD : H_FWC, $urandom());
                result(9, n, "too many words, and more behind them");
            end
            7: begin                                    // a length that cannot be; what was there stays
                case (rnd(0, 5))
                    0: x = 0; 1: x = 28; 2: x = 4 * n + rnd(1, 3); 3: x = 4 * WORDS + 4; 4: x = 32'h8000_0000 | 4 * n; default: x = 32'h0001_0000 * rnd(1, 65535) + 4 * n;
                endcase
                hwr(H_FWS, x); result(8, -1, $sformatf("%h bytes", x)); n_bad++;
                repeat (rnd(0, 3)) hwr(one_in(2) ? H_FWD : H_FWC, $urandom());
                result(8, -1, "words behind a wrong length");
            end
            8: begin                                    // whole, but it says that it is longer or shorter
                do i = rnd(8, WORDS); while (i == n);
                w[1] = 4 * i; w[n-1] = crc(w, n - 1);
                hwr(H_FWS, 4 * n); send(0, n); hwr(H_FWC, 0); result(12, n, "another length in it"); n_bad++;
            end
            9: begin                                    // nobody has started one
                hrd(H_FWR, q);
                if (q[3:0] == 2) begin hwr(H_FWS, 0); hrd(H_FWR, q); end
                if (one_in(2)) hwr(H_FWD, $urandom()); else hwr(H_FWC, $urandom());
                result(q[3] ? q[3:0] : 14, -1, "a word or a check without a start");
                n_bad++;
            end
            10: begin                                   // begun again in the middle
                hwr(H_FWS, 4 * rnd(8, WORDS)); send(0, rnd(0, 7)); hwr(H_FWS, 4 * n); send(0, n); hwr(H_FWC, 0); accepted(n); result(1, n, "second start");
            end
            11: begin                                   // nothing but zeros, ones, or no magic
                for (i = 0; i < WORDS; i++) w[i] = kinds[11] % 3 == 0 ? 0 : kinds[11] % 3 == 1 ? 32'hFFFF_FFFF : w[i];
                if (kinds[11] % 3 == 2) begin w[0] = MAGIC ^ (32'd1 << rnd(0, 31)); w[n-1] = crc(w, n - 1); end
                hwr(H_FWS, 4 * n); send(0, n); hwr(H_FWC, 0); result(11, n, "no image"); n_bad++;
            end
            12: begin                                   // the CRC complemented, of one word more, of nothing
                case (rnd(0, 2)) 0: w[n-1] = ~w[n-1]; 1: w[n-1] = crc(w, n); default: w[n-1] = 0; endcase
                hwr(H_FWS, 4 * n); send(0, n); hwr(H_FWC, 0); result(13, n, "wrong check sum"); n_bad++;
            end
            13, 14: begin                               // a reset, a loss of power, a start of the core or a drop somewhere on the way
                automatic int k = rnd(0, n + 1), what = rnd(0, 5);
                hwr(H_FWS, 4 * n);
                send(0, k > n ? n : k);
                if (k > n) begin hwr(H_FWC, 0); repeat (rnd(0, n + 6)) @(posedge clk); end
                case (what)
                    0: begin reset_sb(); check_lost(k > n, n); return; end
                    1: begin if (one_in(2)) power_loss(); else op_dip(); return; end
                    2, 3: if (m_go) begin start_again(rnd(0, 2)); again = 1; end
                    4: if (m_go && core_rst_n && m_good[m_act]) begin pwr(24'h6C, 32'h0BAD); m_good[m_act] = 0; {m_sure, m_tries} = '0; settle(4); again = 1; end
                    default: ;
                endcase
                if (k <= n) begin send(k, n); hwr(H_FWC, 0); accepted(n); result(1, n, "disturbed"); end
                else begin                              // it ended while something else happened: before or after it
                    result(1, n, "disturbed while it was checked");
                    hrd(H_FWR, q);
                    m_good = q[5:4]; m_act = int'(q[6]); m_next = int'(q[7]); n_good++;
                    if (m_good[m_act] && mem[m_act][n-1] == w[n-1] && mem[m_act][1] == w[1]) begin cur = w; cur_n = n; end
                    if (!(m_good[1 - m_act] || (m_good[m_act] && cur_n == n))) bad("a good image got lost");
                    nxt = w; nxt_n = n;
                end
            end
            default: ;
        endcase
        settle(4);
        check_state($sformatf("after download kind %0d", kind));
    endtask

    // RESETSB_n: the images stay, everything else begins again. `maybe`: the check was running
    task automatic check_lost(bit maybe, int n);
        logic [31:0] q;
        hrd(H_FWR, q);
        want("result after RESETSB_n", {28'd0, q[3:0]}, 0);
        if (maybe && q[4 + (1 - m_act)] && !m_good[1 - m_act]) begin m_good[1 - m_act] = 1; nxt = w; nxt_n = n; m_next = 1 - m_act; swap(); end
        else if (maybe && int'(q[6]) != m_act && m_good[m_act] == q[4 + m_act]) begin m_good[1 - m_act] = 1; nxt = w; nxt_n = n; m_next = 1 - m_act; swap(); end
        check_state("after RESETSB_n");
    endtask
    task automatic reset_sb();
        n_reset++;
        calm = 1;
        resetsb_n = 0;
        for (int k = 0; k < 400 && aon_ok(); k++) settle(1);
        if (aon_ok()) bad("RESETSB_n has no effect");
        settle(rnd(1, 40));
        {l_run, l_fatal, l_stop, l_tab, l_trip, l_light, l_shut, l_irq, l_rq, dead} = '0;
        m_strap = strap;
        #(rnd(1, 9999)) resetsb_n = 1;
        wait (aon_ok());
        settle(30);
        resetbd_n = 0; settle(60); resetbd_n = 1;       // 7.4: nothing starts without it
        {m_rom, m_open, m_sure, m_told} = '0;
        m_go = strap[0];
        swap();
        if (early && m_go) begin                        // the program is faster than the channels
            for (int k = 0; k < 80 && !core_rst_n; k++) settle(1);
            want_trip = 1; pwr(24'h058, 32'h4845_0001); settle(20);
            if (ready) bad("READY although no channel has started");
        end
        all_channels_up();
        if (early && m_go) begin
            for (int k = 0; k < 200 && !ready; k++) settle(1);
            settle(4); if (!ready || !cattrip) bad("CATTRIP of the program does not follow READY");
            pwr(24'h058, 32'h4845_0000); settle(3); want_trip = 0;
        end
        calm = 0;
    endtask
    task automatic power_loss();                        // the detector of the supplies falls: the memories have lost their contents
        logic [31:0] q;
        n_reset++;
        vdd_ok = 0;
        #(rnd(1, 40) * 1000);
        settle(rnd(3, 50));
        vdd_ok = 1;
        settle(30);
        hrd(H_FWR, q);
        want("good images after a loss of power", {30'd0, q[5:4]}, 0);
        m_good = 0; m_act = 0; m_next = 0;
        at_op = "power back";
        power_up();
    endtask

    // The supplies are away for a moment, the always-on one stays: the core stops, begins again in the ROM, and all that depends on the memories is forgotten
    task automatic op_dip();
        logic [31:0] q;
        n_dip++;
        calm = 1;
        #(rnd(0, 9999));
        fork
            begin
                vdd_ok = 0;
                if (one_in(2)) #(dip + rnd(0, 9999)); else begin settle(rnd(3, 60)); #(dip); end
                vdd_ok = 1;
            end
            begin
                for (int i = 0; i < 6 && core_rst_n; i++) @(posedge clk);
                if (core_rst_n) bad("the core runs on although its memories were without supply");
            end
        join
        m_good = 0; m_act = 0; m_next = 0;
        {m_open, m_sure, m_bites} = '0; m_tries = int'(m_go);
        settle(60);
        if (core_rst_n != m_go) bad("the core does not come back after a dip of the supplies");
        hrd(H_FWR, q); want("H_FWR after a dip of the supplies", q, 0);
        if (one_in(2)) begin hwr(H_FWD, $urandom()); result(14, 0, "a word after a dip"); end
        if (m_go) begin hrd(H_STS, q); want("H_STS after a dip", {16'd0, q[15:6], q[3:0]}, {16'd0, 4'd0, 4'd1, 2'b00, 4'b0001}); end
        check_state("after a dip");
        resetbd_n = 0; {l_run, l_tab, l_irq, l_fatal, l_stop, l_trip, l_light, l_shut, l_rq, dead} = '0; settle(60); resetbd_n = 1;
        all_channels_up();                              // the die itself wants to be started again, as today
        calm = 0;
    endtask

    // ------------------------------------------------------------ start and stop of the core. how: 0 H_CTL[2], 1 watchdog, 2 program
    task automatic start_again(int how);
        automatic int low = 0, act = m_act;
        n_starts++;
        fork
            case (how)
                0: hwr(H_CTL, {28'd0, m_open, 1'b1, m_rom, 1'b1});
                1: begin @(posedge clk); hang <= 1; @(posedge clk); hang <= 0; end
                default: pwr(24'h6C, 32'h5E7A);
            endcase
        join
        for (int i = 0; i < 60 && core_rst_n; i++) @(posedge clk);
        if (core_rst_n) begin bad($sformatf("the core has not been started again (way %0d)", how)); return; end
        while (!core_rst_n && low < 100) begin low++; @(posedge clk); end
        if (low < 4) bad("the reset of the core is shorter than 4 cycles");
        if (low >= 100) bad("the core does not come back");
        swap();
        if (how == 1) m_bites++;
        if (m_act != act) begin m_sure = 0; m_tries = 0; end
        m_tries++;
    endtask
    task automatic op_start();
        logic [31:0] q; int how;
        automatic int act;
        if (!m_go) begin
            m_rom = one_in(3); m_open = one_in(2);
            hwr(H_CTL, {28'd0, m_open, 1'b0, m_rom, 1'b1});
            m_go = 1; settle(40);
            if (!core_rst_n) bad("the core does not run after H_CTL[0]");
            m_bites = 0; m_tries = 1;
            hrd(H_STS, q); want("H_STS after the start", {q[27:24], q[15:12], q[11:8], q[3:0]}, {m_strap, 4'd0, 4'd1, 4'b0001});
            if (!m_told) begin                          // it has said nothing: whatever the host has written, it reads zeros
                hwr(H_ARG, $urandom()); hwr(H_CMD, $urandom());
                for (int i = 0; i < 6; i++) begin
                    how = i == 0 ? H_CMD : i == 1 ? H_ARG : i == 2 ? H_ANS : i == 3 ? H_DATA : 16 + rnd(0, 15);
                    hrd(5'(how), q); want($sformatf("offset %h before the program has said anything", 12'h280 + 4 * how), q, 0);
                end
            end
            m_told = 1;
            pwr(24'h68, 32'h0000_0055); hrd(H_STS, q); want("what the program says", {24'd0, q[23:16]}, 32'h55);
        end else if (one_in(4)) begin
            hwr(H_CTL, {28'd0, m_open, 1'b0, m_rom, 1'b0}); m_go = 0; settle(10);
            if (core_rst_n) bad("the core runs although the host has stopped it");
            if (reg_ready) bad("an answer for a core in reset");
            want_trip = 0; lift_max = 0;
            settle(4); swap();
            hrd(H_STS, q); want("H_STS, stopped", {27'd0, q[0], q[15:12]}, 0);
        end else begin
            // a clean beginning: stop and start, then several starts in a row
            hwr(H_CTL, {28'd0, m_open, 1'b0, m_rom, 1'b0}); settle(10); swap(); want_trip = 0; lift_max = 0;
            hwr(H_CTL, {28'd0, m_open, 1'b0, m_rom, 1'b1}); settle(40);
            m_bites = 0; m_tries = 1;                   // what the image has said about itself stands as long as it is the same one
            repeat (rnd(1, 5)) begin
                how = rnd(0, 2);
                pwr(24'h038, $urandom() | 1); pwr(24'h00C, 32'h3F);
                start_again(how);
                settle(6);
                pwant("mask of the interrupts after a start", 24'h038, 0); pwant("causes that reach the core after a start", 24'h00C, 0);
                hrd(H_STS, q);
                want($sformatf("H_STS after way %0d", how), {16'd0, q[15:12], q[11:8], 1'b0, q[6], 1'b0, 1'b0, q[3:0]},
                     {16'd0, 4'(m_bites), 4'(m_tries), 1'b0, m_sure, 2'b00, 2'(how == 0 ? 1 : how == 1 ? 2 : 3), 1'(how == 1), 1'b1});
                if (one_in(3)) begin pwr(24'h6C, 32'h600D); m_sure = 1; m_tries = 0; settle(6); hrd(H_STS, q); want("confirmed", {24'd0, 1'b0, q[6], q[11:8], 2'd0}, {24'd0, 1'b0, 1'b1, 4'd0, 2'd0}); end
            end
        end
        check_state("after a start");
    endtask
    task automatic op_drop();                           // the program throws its image away
        if (!m_go || !core_rst_n) return;
        pwr(24'h6C, 32'h0BAD);
        m_good[m_act] = 0; {m_sure, m_tries} = '0;
        if (m_good[1 - m_act]) begin nxt_n = int'(mem[1 - m_act][1] / 4); nxt = mem[1 - m_act]; m_next = 1 - m_act; end else m_next = m_act;
        settle(4);
        check_state("after a drop");
        start_again(2);
        settle(4);
        check_state("after the start behind it");
    endtask

    // ------------------------------------------------------------ words between host and program
    int n_cmd = 0;                                      // the last four bits of the command: all of them in their turn
    task automatic op_words();
        logic [31:0] q, x, y; int n;
        logic [31:0] keep [WORDS];
        if (!m_go || !core_rst_n) begin                 // held: what the program has not said reads as 0
            return;
        end
        pwr(24'h68, 32'h11); m_told = 1;
        tidy = 1; settle(4);                            // cause 4 and 5: a download has ended, the program has written into its image
        pwr(24'h070, 1); pwr(24'h044, 7); prd(24'h008, q); want("causes 4 and 5, cleared", {30'd0, q[5:4]}, 0);
        x = one_in(2) ? 0 : 4 * WORDS + 4; hwr(H_FWS, x); prd(24'h008, q); want("cause 4 after a download", {30'd0, q[5:4]}, 1);
        blind = m_strap[2]; keep = mem[m_act];
        write_now = 1; settle(5);
        if (blind) begin                                // FW_DBG: this one write has come through. The old word is put back
            n = 0;
            for (int i = 0; i < WORDS; i++) begin n += int'(mem[m_act][i] != keep[i]); mem[m_act][i] <= keep[i]; end
            want("words that the debugger has changed", n, 1);
            settle(3); blind = 0;
        end
        if (core_rst_n) begin
            prd(24'h044, q); want("a write into the image", {29'd0, q[2:0]}, m_strap[2] ? 0 : 4);
            prd(24'h008, q); want("cause 5 with it", {31'd0, q[5]}, {31'd0, !m_strap[2]});
        end
        pwr(24'h044, 7); tidy = 0;
        for (int i = 0; i < 6; i++) begin
            x = $urandom(); n = rnd(0, 15);
            pwr(24'h100 + 4 * (16 + n), x); hrd(5'(16 + n), q); want($sformatf("word %0d of the program", n), q, x);
        end
        for (int i = 0; i < 4; i++) begin
        x = $urandom(); y = {28'($urandom()), 4'(n_cmd)}; n_cmd++;
        hwr(H_ARG, x); hwr(H_CMD, y);
        settle(3);
        prd(24'h008, q); want("cause 0 with a command", {31'd0, q[0]}, 1);
        hrd(H_ANS, q); want("a command waits", {31'd0, q[31]}, 1);
        pwant("command", 24'h100 + 4 * H_CMD, y); pwant("argument", 24'h100 + 4 * H_ARG, x);
        x = $urandom();
        pwr(24'h100 + 4 * H_DATA, x); pwr(24'h100 + 4 * H_ANS, 32'hABCD_0000 | y);
        hrd(H_ANS, q); want("answer", q, {16'd0, y[15:0]}); hrd(H_DATA, q); want("data of the answer", q, x);
        prd(24'h008, q); want("cause 0 after the answer", {31'd0, q[0]}, 0);
        end
        n = rnd(0, 7);                                  // the host writes where it cannot
        case (n) 0: hwr(H_STS, x); 1: hwr(H_ANS, x); 2: hwr(H_DATA, ~x); 3: hwr(H_FWR, x); default: hwr(5'(16 + n), x); endcase
        hrd(H_DATA, q); want("data after a write of the host", q, x);
    endtask

    // ------------------------------------------------------------ registers of the channels
    task automatic op_channel();
        logic [31:0] q, x; bit ok; int c, n0; logic we; logic [3:0] strb; logic [17:0] a; bit exp_ok, exp_err; logic [15:0] n_miss;
        if (!m_go || !core_rst_n) return;
        c = rnd(0, NCH - 1); we = one_in(2); strb = one_in(4) ? 4'($urandom()) : 4'hF; a = {6'(one_in(2) ? 0 : $urandom()), 10'($urandom()), 2'b00};
        tidy = 1; settle(4);
        pwr(24'h044, 7); prd(24'h044, q); want("flags after clearing", {29'd0, q[2:0]}, 0); n_miss = q[31:16];
        n0 = m_count[c]; x = $urandom();
        exp_err = a[11:8] == 5;
        exp_ok  = ch_on[c] && !dead[c] && (!we || (m_open && strb == 4'hF)) ;
        bus(we, {2'b01, 4'(c), a}, x, q, ok, strb);
        if (!ok) begin tidy = 0; return; end
        settle(20);
        n_frames++;
        if (we && !(m_open && strb == 4'hF)) begin
            n_deny++;
            if (m_count[c] != n0) bad($sformatf("a write without permission was executed (open %0d, strobes %b)", m_open, strb));
        end
        if (we && exp_ok) n_wr++;
        if (exp_ok) begin
            if (m_count[c] != n0 + 1 || m_last[c] != {2'b00, a} || m_we_q[c] != we) bad($sformatf("channel %0d: register %h, write %0d not executed once", c, a, we));
            want("data", q, we || exp_err ? 0 : {12'(c + 1), 2'b00, a});
        end else want("data of a refused access", q, 0);
        prd(24'h044, q);
        want("flags of the access", {29'd0, q[2:0]}, exp_ok ? {30'd0, exp_err, 1'b0} : 1);
        want("failed accesses", {16'd0, q[31:16]}, {16'd0, 16'(n_miss + 16'(!exp_ok || exp_err))});
        tidy = 0;
        if (!exp_ok || exp_err) begin
            want("channel of the failed access", {27'd0, q[12:8]}, c);
            pwant("its address", 24'h048, {8'd0, 2'b01, 4'(c), a});
        end
        // an own register takes whole words only
        strb = 4'(rnd(0, 14));
        pwr(24'h038, x); bus(1, 24'h038, ~x, q, ok, strb); if (ok) pwant($sformatf("mask after a write with strobes %b", strb), 24'h038, 32'(x[NCH-1:0]));
        pwr(24'h038, 0);
        // a hole of the own registers
        a = 18'(12'h400 + 4 * rnd(0, 255));
        bus(0, {6'd0, a}, 0, q, ok); if (ok) want("a hole", q, 0);
    endtask

    // ------------------------------------------------------------ levels and events
    task automatic op_events();
        logic [31:0] q; logic [NCH-1:0] x, y, was_run, was_fatal; bit ok;
        if (!m_go || !core_rst_n) return;
        n_ev++;
        for (int c = 0; c < NCH; c++) if (ch_on[c]) begin bus(0, {2'b01, 4'(c), 18'h300}, 0, q, ok); end      // the first frame: from now on interrupts come up
        settle(60);
        pwr(24'h034, '1); pwr(24'h03C, '1);
        prd(24'h034, q); want("rises after clearing", q, 0);
        prd(24'h03C, q); want("changes after clearing", q, 0);
        // interrupts: a level that stands for a while and falls again must not be lost
        x = NCH'($urandom()) & ch_on & ~l_irq;
        l_irq = l_irq | x;
        fork settle(260); repeat (60) prd(24'h000, q); join     // the rise comes in the middle of accesses
        prd(24'h030, q); want("level of the interrupts", q, 32'(l_irq & ch_on));
        l_irq = l_irq & ~x;
        settle(260);
        prd(24'h030, q); want("level of the interrupts afterwards", q, 32'(l_irq & ch_on));
        prd(24'h034, q); want("rises", q, 32'(x));
        y = NCH'($urandom());
        pwr(24'h038, 32'(y)); prd(24'h008, q); want("cause 1", {31'd0, q[1]}, {31'd0, (x & y) != 0});
        pwr(24'h00C, 32'h3F); settle(3); prd(24'h008, q); want("lines to the core", {26'd0, irq}, {26'd0, q[5:0]});
        pwr(24'h034, 32'(y)); prd(24'h034, q); want("rises after clearing some", q, 32'(x & ~y));
        // run, fatal
        was_run = l_run; was_fatal = l_fatal;
        l_run = NCH'($urandom()) | NCH'(1); l_fatal = NCH'($urandom()) & NCH'($urandom());
        l_stop = NCH'($urandom()); l_tab = NCH'($urandom()); l_light = NCH'($urandom()); l_shut = NCH'($urandom()) & NCH'($urandom()) & NCH'($urandom()); l_trip = l_shut;
        settle(8);
        pwant("runs", 24'h010, 32'(l_run)); pwant("fatal", 24'h014, 32'(l_fatal)); pwant("stopped", 24'h018, 32'(l_stop)); pwant("tables", 24'h01C, 32'(l_tab));
        pwant("may be spoken to", 24'h020, 32'(ch_on)); pwant("light throttling", 24'h024, 32'(l_light)); pwant("shutdown", 24'h028, 32'(l_shut)); pwant("heat alarm", 24'h02C, 32'(l_trip));
        prd(24'h03C, q); want("changes", q, 32'((was_run ^ l_run) | (was_fatal ^ l_fatal)));
        prd(24'h004, q); want("pins", q, {22'd0, range, 2'd0, cattrip, ready, m_strap});
        l_run = '1; l_fatal = '0; l_stop = '0; l_tab = '1; l_light = '0; l_shut = '0; l_trip = '0;
        settle(8);
        pwr(24'h00C, 0);
    endtask

    // ------------------------------------------------------------ heat
    task automatic op_heat();
        logic [31:0] q, x; int top, k, own; logic [NTS-1:0] valid; bit cold;
        n_heat++;
        cold = n_heat % 3 == 0;                         // then a small word of the program is the largest one
        hold = 1;
        valid = one_in(4) ? '0 : NTS'($urandom());
        if (n_heat % 3 == 1) valid[NTS-1] = 1;          // then the last core die is the hottest one
        for (int i = 0; i < NTS; i++) begin ts[i] = {!ts[i][9], valid[i], 8'(cold ? rnd(0, 20) : n_heat % 3 == 1 ? (i == NTS - 1 ? 191 : rnd(0, 100)) : rnd(0, 190))}; last_turn[i] = now; end
        tj = 8'(rnd(0, cold ? 20 : 190));
        settle(OLD);
        top = 0; for (int i = 0; i < NTS; i++) if (valid[i] && ts[i][7:0] > top) top = int'(ts[i][7:0]);
        want("what the channels see", 32'(tj_aon), int'(tj) > top ? (int'(tj) > lift_max ? int'(tj) : lift_max) : top > lift_max ? top : lift_max);
        if (m_go && core_rst_n) begin
            prd(24'h050, q);
            want("tj", 32'(q[7:0]), 32'(tj)); want("hottest core die", 32'(q[15:8]), top);
            if (top != 0 && (!valid[q[19:16]] || int'(ts[q[19:16]][7:0]) != top)) bad("the number of the hottest core die is wrong");
            k = rnd(0, NTS - 1); prd(24'h080 + 4 * k, q); want("sensor", {23'd0, q[8:0]}, {23'd0, ts[k][8:0]});
            // the program adds something: only with the key
            own = cold ? rnd(25, 49) : rnd(0, 200);
            pwr(24'h054, own); settle(3); want("lift without the key", 32'(tj_aon), int'(tj) > top ? (int'(tj) > lift_max ? int'(tj) : lift_max) : top > lift_max ? top : lift_max);
            if (own > lift_max) lift_max = own;
            pwr(24'h054, 32'h4845_0000 | own); settle(3); lift_max = own;
            want("lift", 32'(tj_aon), int'(tj) > top ? (int'(tj) > own ? int'(tj) : own) : top > own ? top : own);
            pwr(24'h058, 1); settle(3); want("CATTRIP without the key", {31'd0, cattrip}, {31'd0, want_trip || cattrip_t});
            if (one_in(2)) begin
                want_trip = 1; pwr(24'h058, 32'h4845_0001); settle(3); want("CATTRIP of the program", {31'd0, cattrip}, 1);
                hrd(H_STS, q); want("the host sees it", {31'd0, q[5]}, {31'd0, !cattrip_t});
                pwr(24'h058, 32'h4845_0000); settle(3); want_trip = 0; settle(2); want("CATTRIP taken back", {31'd0, cattrip}, {31'd0, cattrip_t});
            end
            pwr(24'h05C, 100); prd(24'h008, q); if ((top >= 100 || tj >= 100) && !q[3]) bad("no cause although the limit is reached");
            prd(24'h060, x); if (top < 100 && tj < 100 && x == 0 && q[3]) bad("a cause although the limit is not reached and no sensor is silent");
            pwr(24'h05C, 0);
            pwr(24'h054, 32'h4845_0000); settle(3); lift_max = 0;
        end
        hold = 0;
    endtask
    task automatic op_silent();                         // sensors that stand still are found between LIFE and 2 LIFE cycles later, and come back
        logic [31:0] q; logic [NTS-1:0] m, v; int t0;
        if (!m_go || !core_rst_n) return;
        n_silent++;
        for (int i = 0; i < NTS; i++) begin ts[i] = {!ts[i][9], 1'b1, 8'd70}; last_turn[i] = now; end
        settle(2 * LIFE + 400);
        prd(24'h060, q); want("silent sensors, all turn", q, 0);
        m = NTS'($urandom()) | NTS'(1); mute = m;
        settle(LIFE - 1500);
        prd(24'h060, q); want("silent sensors, too early", q, 0);
        settle(LIFE + 1500 + 400);
        prd(24'h060, q); want("silent sensors", q, 32'(m));
        pwr(24'h00C, 8); settle(3); if (!irq[3]) bad("a silent sensor is no cause"); pwr(24'h00C, 0);
        hrd(H_STS, q); want("the host is told", {31'd0, q[4]}, 1);
        mute = '0;
        settle(2 * LIFE + 1500);
        prd(24'h060, q); want("silent sensors, all turn again", q, 0);
    endtask

    // ------------------------------------------------------------ the host turns the lock at any moment of a write: the whole write or nothing, the
    // program is told which, and the next access gets its own answer
    task automatic lock(input bit o); hwr(H_CTL, {28'd0, o, 1'b0, m_rom, 1'b1}); m_open = o; endtask
    task automatic op_lock();
        logic [31:0] q, x; bit ok; int c, c2, n0; logic [17:0] a;
        if (!m_go || !core_rst_n) return;
        c = rnd(0, NCH - 1); c2 = rnd(0, NCH - 1);
        if (!ch_on[c] || !ch_on[c2] || dead[c] || dead[c2]) return;
        tidy = 1; settle(4);
        lock(!one_in(4));
        pwr(24'h044, 7);
        a = {6'($urandom()), 10'($urandom()), 2'b00}; if (a[11:8] == 5) a[8] = 0;
        x = $urandom(); n0 = m_count[c]; turning = 1;
        fork
            bus(1, {2'b01, 4'(c), a}, x, q, ok);
            begin settle(rnd(0, 110)); lock(!m_open); end
        join
        if (!ok) begin turning = 0; tidy = 0; return; end
        if (m_count[c] == n0 + 1) begin
            n_kept++;
            if (m_last[c] != {2'b00, a} || m_we_q[c] !== 1 || m_data[c] !== x) bad($sformatf("the lock was turned during a write of %h to register %h of channel %0d: %h came to %h", x, a, c, m_data[c], m_last[c]));
        end else begin
            n_cut++;
            if (m_count[c] != n0) bad("the lock was turned during a write: it was executed more than once");
        end
        prd(24'h044, q); want("the program is told whether its write has come through", {29'd0, q[2:0]}, m_count[c] == n0 ? 1 : 0);
        n0 = m_count[c2];
        bus(0, {2'b01, 4'(c2), 18'h00300}, 0, q, ok); if (ok) want("the read behind a write during which the lock was turned", q, {12'(c2 + 1), 20'h00300});
        if (m_count[c2] != n0 + 1) bad("the read behind a write during which the lock was turned was not executed once");
        settle(150);
        turning = 0; tidy = 0;
    endtask

    // ------------------------------------------------------------ a reset of the core or of the stack while an access is under way
    task automatic op_cut();
        logic [31:0] q; bit ok; int c, n0;
        if (!m_go || !core_rst_n) return;
        c = rnd(0, NCH - 1);
        dead[c] = one_in(3);
        fork
            bus(one_in(2), {2'b01, 4'(c), 18'h300}, $urandom(), q, ok);
            begin settle(rnd(1, 70)); start_again(rnd(0, 1)); end
        join
        // The new core asks at once: its answer must be its own
        n0 = 0;
        c = (c + 1) % NCH;
        bus(0, 24'h000, 0, q, ok); if (ok) want("first answer after a reset in the middle of an access", q, 32'h3142_434D);
        bus(0, {2'b01, 4'(c), 18'h300}, 0, q, ok); if (ok && ch_on[c]) want("second answer", q, {12'(c + 1), 20'h300});
        settle(1200);                                   // the silent channel gives up
        dead = '0;
        settle(1200);
        pwant("a late answer has come home", 24'h040, 0);
    endtask

    // ------------------------------------------------------------ a reset of one channel, as the host writes it into its BUCR
    task automatic op_bucr();
        automatic int c = rnd(0, NCH - 1), k = 0;
        l_rq[c] = 1; settle(10); l_rq[c] = 0;
        while (ch_on[c] && k < 200) begin k++; settle(1); end
        if (k >= 200) begin bad("BUCR without effect"); return; end
        l_run[c] = 0; l_tab[c] = 0; l_irq[c] = 0;
        settle(6);
        op_channel();
        while (!ch_on[c] && k < 2000) begin k++; settle(1); end
        l_run[c] = 1; l_tab[c] = 1;
        settle(20);
    endtask

    // ------------------------------------------------------------ never started: every word reads as 0, whatever the host writes elsewhere
    task automatic op_held();
        logic [31:0] q;
        strap[0] = 0;
        reset_sb();
        for (int i = 0; i < 32; i++) begin              // the host writes everything but H_CTL and the start of a download; nobody is there
            if (i != H_CTL && i != H_FWS && one_in(2)) hwr(5'(i), $urandom());
        end
        for (int i = 0; i < 32; i++) begin hrd(5'(i), q); if (i != H_FWR) want($sformatf("offset %h while the core was never started", 12'h280 + 4 * i), q, 0); end
        if (core_rst_n) bad("the core runs although STRAP[0] = 0");
        strap = 4'($urandom()) | 4'(one_in(3));
    endtask

    initial begin $assertoff; #150ns $asserton; end     // resets are levels in silicon, but edges in a simulator
    initial begin
        void'($value$plusargs("ops=%d", ops));
        void'($value$plusargs("only=%s", only));
        void'($value$plusargs("dip=%d", dip));
        foreach (kinds[i]) kinds[i] = 0;
        strap = 4'($urandom()) & 4'hE;
        power_up();
        op_held();
        for (int n = 0; n < ops && n_err < 30; n++) begin
            automatic int r = rnd(0, 99);
            at_op = only != "" ? only : r < 34 ? "download" : r < 48 ? "start" : r < 56 ? "words" : r < 66 ? "channel" : r < 70 ? "lock" : r < 75 ? "events" : r < 82 ? "heat" : r < 86 ? "cut"
                  : r < 89 ? "bucr" : r < 91 ? "drop" : r < 93 ? "reset" : r < 94 ? "held" : r < 95 ? "silent" : "power";
            if (only != "") begin
                if (!m_go) op_start();
                if (n % 3 == 0) begin download(0); start_again(0); end
            end
            case (at_op)
                "download": download(rnd(0, 14));
                "start":    op_start();
                "words":    op_words();
                "channel":  repeat (4) op_channel();
                "lock":     repeat (6) op_lock();
                "events":   op_events();
                "heat":     op_heat();
                "cut":      op_cut();
                "bucr":     op_bucr();
                "drop":     op_drop();
                "reset":    begin strap = 4'($urandom()); early = one_in(2); reset_sb(); early = 0; check_state("after RESETSB_n"); end
                "held":     op_held();
                "silent":   op_silent();
                default:    if (one_in(4)) power_loss(); else op_dip();
            endcase
        end
        if (only == "") begin                           // once in every run, whatever the dice say
            at_op = "head"; op_head();
            if (!m_go) op_start();
            at_op = "silent"; op_silent();
        end
        $display("%0d operations: %0d good downloads, %0d refused; %0d starts of the core, %0d resets or losses of power; %0d accesses to channels, %0d writes, %0d refused writes", ops, n_good, n_bad,
                 n_starts, n_reset, n_frames, n_wr, n_deny);
        $display("the lock was turned during %0d writes: %0d came through whole, %0d not at all", n_kept + n_cut, n_kept, n_cut);
        $display("%0d times events, %0d heat, %0d silent sensors; %0d dips; %0d comparisons with today's die, %0d words read by the core", n_ev, n_heat, n_silent, n_dip, n_twin, n_img);
        if (only == "" && ops >= 100) if (n_good < ops / 20 || n_bad < ops / 20 || n_wr == 0 || n_deny == 0 || n_heat == 0 || n_ev == 0) bad("the test has not met what it is for");
        if (n_err == 0) $display("PASSED"); else $display("FAILED: %0d", n_err);
        $finish;
    end
    initial begin #(64'd60_000_000_000); bad("no end"); $display("FAILED: %0d", n_err); $finish; end
endmodule
`default_nettype wire
