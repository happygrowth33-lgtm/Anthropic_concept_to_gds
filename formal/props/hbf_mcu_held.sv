// The processor of the base die, held in reset for ever, changes nothing of what the die does. Two wrappers for hbf_mcu_held.py; every input is free in every step,
// the clocks too, so any relation between them is in it, and both edges. `ck` only ends the state before the first reset.
// The end in a channel: no wire down has ever moved. The host's way to the registers is a wire, also during a reset.
module held_ch (
    input  wire         ck, refclk, aon_n, lclk, sb_n, ch_on, irq, h_valid, h_we, h_mmio, sb_ack, sb_err,
    input  wire  [19:0] h_addr,
    input  wire  [31:0] h_wdata, sb_rdata
);
    logic        begun, aon_rst_n, rst_n, up, h_ack, h_err, sb_valid, sb_we, sb_mmio;
    logic [19:0] sb_addr;
    logic [31:0] h_rdata, sb_wdata;
    initial begun = 1'b0;
    always_ff @(posedge ck) begun <= 1'b1;
    assign aon_rst_n = aon_n && begun;
    assign rst_n     = sb_n && begun;
    hbf_mcu_ch dut (.refclk, .aon_rst_n, .dn(1'b0), .up, .lclk, .rst_n, .ch_on, .irq, .h_valid, .h_ack, .h_we, .h_mmio, .h_addr, .h_wdata, .h_rdata, .h_err,
        .sb_valid, .sb_ack, .sb_we, .sb_mmio, .sb_addr, .sb_wdata, .sb_rdata, .sb_err);
    always_comb begin
        a_down: assert ({sb_valid, sb_we, sb_mmio, sb_addr, sb_wdata} == {h_valid, h_we, h_mmio, h_addr, h_wdata});
        a_back: assert ({h_ack, h_rdata, h_err} == {sb_ack, sb_rdata, sb_err});
        a_up:   assert (!up);
    end
endmodule

// The middle: STRAP[0] = 0, and the host never writes a 1 into H_CTL[0]. One answer at a time, as hbf_aon gives them (rq_ack[turn]). The core in reset asks for
// nothing (reg_valid of ctl_core is a flip-flop with that reset). SENSORS = 0: none is there, as today.
module held_mid
    import hbf_die_pkg::*;
#(
    parameter int NCH = 16, FAR = 8, NTS = 16, BANK_LG = 15,
    parameter bit SENSORS = 1'b1
) (
    input  wire                     ck, clk, por_n, vdd_ok, ready, cattrip_aon, hang, any_ack,
    input  wire  [3:0]              strap_i,
    input  wire  [7:0]              tj,
    input  wire  [NTS-1:0][9:0]     ts_i,
    input  wire  [1:0]              temp_range,
    input  all_t [1:0]              all_i,
    input  cmd_t [1:0][FAR-1:0]     cmd_i,
    input  rsp_t [1:0][FAR-1:0]     rsp_i,
    input  wire  [$clog2(FAR):0]    who,
    input  wire  [1:0][FAR-1:0]     b_up,
    input  wire                     asks, reg_write, c_ce, c_we,
    input  wire  [23:0]             reg_addr,
    input  wire  [31:0]             reg_wdata, c_d,
    input  wire  [3:0]              reg_strb, c_be,
    input  wire  [BANK_LG-3:0]      c_a,
    input  wire  [1:0][31:0]        m_q
);
    logic                   begun, cattrip, core_rst_n;
    logic [7:0]             tj_aon;
    all_t [1:0]             a_all, b_all;
    cmd_t [1:0][FAR-1:0]    a_cmd;
    rsp_t [1:0][FAR-1:0]    b_rsp;
    logic [1:0][FAR-1:0]    b_dn;
    logic [NTS-1:0][9:0]    ts;
    logic [1:0]             win;                        // the answer of this cycle belongs to 0x280 to 0x2FF
    logic                   ce;                         // without sensors the first reset lasts for one edge of the clock at least, so nothing random is left behind the pins
    initial begun = 1'b0;
    assign ce = SENSORS ? ck : clk;
    always_ff @(posedge ce) begun <= 1'b1;
    always_comb begin
        a_all = all_i; a_cmd = cmd_i; b_rsp = rsp_i; ts = ts_i; win = '0;
        for (int s = 0; s < 2; s++) begin
            a_all[s].refclk    = clk;
            a_all[s].aon_rst_n = all_i[0].aon_rst_n && begun;
            for (int k = 0; k < FAR; k++) begin
                a_cmd[s][k].aq_ack = any_ack && int'(who) == s * FAR + k;
                if (rsp_i[s][k].aq_we && rsp_i[s][k].aq_addr[11:2] == 10'h0A0) b_rsp[s][k].aq_wdata[0] = 1'b0;     // H_CTL[0] stays 0
                win[s] |= a_cmd[s][k].aq_ack && b_rsp[s][k].aq_addr >= 12'h280 && b_rsp[s][k].aq_addr < 12'h300;
            end
        end
        if (!SENSORS) for (int i = 0; i < NTS; i++) ts[i][8] = 1'b0;
    end
    hbf_mcu_mid #(.NCH(NCH), .FAR(FAR), .NTS(NTS), .BANK_LG(BANK_LG)) dut (.clk, .por_n(por_n && begun), .vdd_ok, .strap({strap_i[3:1], 1'b0}), .tj, .tj_aon, .ts, .ready,
        .cattrip_aon, .cattrip, .temp_range, .a_all, .b_all, .a_cmd, .b_rsp, .b_dn, .b_up, .core_rst_n, .hang, .core_strap(), .irq(),
        .reg_valid(asks && core_rst_n), .reg_ready(), .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata(),
        .c_ce, .c_we, .c_be, .c_a, .c_d, .c_q(), .m_ce(), .m_we(), .m_be(), .m_a(), .m_d(), .m_q);
    for (genvar s = 0; s < 2; s++) begin : side
        all_t was, is;
        always_comb begin
            was = a_all[s]; is = b_all[s];
            if (win != '0) {was.aq_rdata, is.aq_rdata} = '0;        // today a 0 without an effect stands there
            a_all_same: assert (is == was);
        end
    end
    always_comb begin
        a_core: assert (!core_rst_n);
        a_dn:   assert (b_dn == '0);
        a_trip: assert (cattrip == cattrip_aon);
        a_tj:   assert (SENSORS ? tj_aon >= tj : tj_aon == tj);
    end
    if (!SENSORS) begin : none
        logic [NTS-1:0] v;
        for (genvar i = 0; i < NTS; i++) begin : one assign v[i] = dut.u_heat.seen[i][8]; end
        always_comb h_none: assert (!begun || !(|v || dut.u_heat.pick[8] || dut.u_heat.s[8] || dut.u_heat.s_q[8] || dut.u_heat.u_s.g_bit[8].u_ff.meta || dut.u_heat.top != '0 ||
                                                dut.u_heat.best != '0 || dut.u_heat.own != '0 || dut.lift != '0));
    end
endmodule

// The middle with a program that does anything it can, at any time, with any watchdog: it asks for any register, writes anywhere, hangs. STRAP[2] = 0 (no debugger), and the
// host has never written a 1 into H_CTL[3]. It can write no register of a channel and no image, cannot hide tj or CATTRIP nor raise CATTRIP before READY,
// and no answer to the host changes outside the window.
module wild_mid
    import hbf_die_pkg::*;
#(
    parameter int NCH = 16, FAR = 8, NTS = 16, BANK_LG = 15
) (
    input  wire                     ck, clk, por_n, vdd_ok, ready, cattrip_aon, hang, any_ack,
    input  wire  [3:0]              strap_i,
    input  wire  [7:0]              tj,
    input  wire  [NTS-1:0][9:0]     ts,
    input  wire  [1:0]              temp_range,
    input  all_t [1:0]              all_i,
    input  cmd_t [1:0][FAR-1:0]     cmd_i,
    input  rsp_t [1:0][FAR-1:0]     rsp_i,
    input  wire  [$clog2(FAR):0]    who,
    input  wire  [1:0][FAR-1:0]     b_up,
    input  wire                     asks, reg_write, c_ce, c_we,
    input  wire  [23:0]             reg_addr,
    input  wire  [31:0]             reg_wdata, c_d,
    input  wire  [3:0]              reg_strb, c_be,
    input  wire  [BANK_LG-3:0]      c_a,
    input  wire  [1:0][31:0]        m_q
);
    logic                   begun, cattrip;
    logic [7:0]             tj_aon;
    all_t [1:0]             a_all, b_all;
    cmd_t [1:0][FAR-1:0]    a_cmd;
    rsp_t [1:0][FAR-1:0]    b_rsp;
    logic [1:0]             win, m_we;
    initial begun = 1'b0;
    always_ff @(posedge ck) begun <= 1'b1;
    always_comb begin
        a_all = all_i; a_cmd = cmd_i; b_rsp = rsp_i; win = '0;
        for (int s = 0; s < 2; s++) begin
            a_all[s].refclk    = clk;
            a_all[s].aon_rst_n = all_i[0].aon_rst_n && begun;
            for (int k = 0; k < FAR; k++) begin
                a_cmd[s][k].aq_ack = any_ack && int'(who) == s * FAR + k;
                if (rsp_i[s][k].aq_we && rsp_i[s][k].aq_addr[11:2] == 10'h0A0) b_rsp[s][k].aq_wdata[3] = 1'b0;     // H_CTL[3] stays 0
                win[s] |= a_cmd[s][k].aq_ack && b_rsp[s][k].aq_addr >= 12'h280 && b_rsp[s][k].aq_addr < 12'h300;
            end
        end
    end
    hbf_mcu_mid #(.NCH(NCH), .FAR(FAR), .NTS(NTS), .BANK_LG(BANK_LG)) dut (.clk, .por_n(por_n && begun), .vdd_ok, .strap({strap_i[3], 1'b0, strap_i[1:0]}), .tj, .tj_aon, .ts, .ready,
        .cattrip_aon, .cattrip, .temp_range, .a_all, .b_all, .a_cmd, .b_rsp, .b_dn(), .b_up, .core_rst_n(), .hang, .core_strap(), .irq(),
        .reg_valid(asks), .reg_ready(), .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata(),
        .c_ce, .c_we, .c_be, .c_a, .c_d, .c_q(), .m_ce(), .m_we, .m_be(), .m_a(), .m_d(), .m_q);
    for (genvar s = 0; s < 2; s++) begin : side
        all_t was, is;
        always_comb begin
            was = a_all[s]; is = b_all[s];
            if (win != '0) {was.aq_rdata, is.aq_rdata} = '0;
            a_all_same: assert (is == was);
        end
    end
    logic was_ready;                                                    // READY one cycle ago
    always_ff @(posedge clk or negedge a_all[0].aon_rst_n) if (!a_all[0].aon_rst_n) was_ready <= 1'b0; else was_ready <= ready;
    always_comb begin
        a_ready: assert (!dut.trip_p || was_ready);                     // the program's CATTRIP only with READY (7.4)
        a_lock:  assert (!(dut.l_valid && dut.we));                     // hbf_mcu_link never sees a write
        a_frame: assert (!(dut.u_link.st == 2'd1 && dut.u_link.n == 6'd49));    // and never sends the 50 bits of one
        a_image: assert (!m_we[dut.u_fw.active] && (m_we == '0 || dut.u_fw.code == 4'd2));
        a_trip:  assert (cattrip || !cattrip_aon);
        a_tj:    assert (tj_aon >= tj);
    end
endmodule

// The download alone (hbf_mcu_fw) with any host, any program and any contents of the memories. Every word of the host that is still expected goes to its place, no other one is
// written. An image counts as good only if every word of it has been read back in order after the last write, the first is the magic word, the second its number of
// bytes, and the last the complement of a sum into which every word before it has gone once. The step of the sum is the function crc32 of the circuit; it is linear,
// and the random test (tb_mcu_mid) compares it with the CRC-32 of zlib. One clock only, so a step of the model is a cycle.
module good_fw #(
    parameter int BANK_LG = 15, localparam int AW = BANK_LG - 2
) (
    input  wire                 clk, rst_i, por_i, kept_i, off, drop, open, c_ce, c_we,
    input  wire  [1:0]          cmd,                                    // of the host: 1 start, 2 a word, 3 check
    input  wire  [31:0]         d, c_d,
    input  wire  [3:0]          c_be,
    input  wire  [AW-1:0]       c_a,
    input  wire  [1:0][31:0]    m_q
);
    logic                   begun, rst_n, por_n, kept, kept_n;
    logic [1:0]             m_ce, m_we;
    logic [1:0][3:0]        m_be;
    logic [1:0][AW-1:0]     m_a;
    logic [1:0][31:0]       m_d;
    initial begun = 1'b0;
    always_ff @(posedge clk) begun <= 1'b1;
    assign {rst_n, por_n} = {rst_i && por_i && begun, por_i && begun};
    // the loss of the memories, as in hbf_mcu_mid
    always_ff @(posedge clk or negedge por_n) if (!por_n) {kept_n, kept} <= '0; else {kept_n, kept} <= {kept, kept_i};
    hbf_mcu_fw #(.BANK_LG(BANK_LG)) dut (.clk, .rst_n, .kept_n, .lost(!kept), .start(cmd == 2'd1), .put(cmd == 2'd2), .check(cmd == 2'd3), .d, .result(), .over(),
        .off, .drop, .open, .c_ce, .c_we, .c_be, .c_a, .c_d, .c_q(), .c_bad(), .m_ce, .m_we, .m_be, .m_a, .m_d, .m_q);

    // what the host may expect: `places` words from a start on, one after the other
    logic           taking, puts;
    logic [AW:0]    came, places;
    assign puts = cmd == 2'd2 && taking && came != places;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {taking, came, places} <= '0;
        else if (!kept) taking <= 1'b0;
        else if (cmd == 2'd1) {taking, came, places} <= {d[1:0] == 0 && d >= 32 && d <= (1 << BANK_LG), (AW+1)'(0), d[2 +: AW + 1]};
        else if (cmd == 2'd3 || (cmd == 2'd2 && !puts)) taking <= 1'b0;
        else if (puts) came <= came + 1'b1;
    always_comb begin
        a_put:   assert (m_we[!dut.active] == puts);
        a_place: assert (!puts || (m_ce[!dut.active] && m_a[!dut.active] == came[AW-1:0] && m_d[!dut.active] == d && &m_be[!dut.active]));
    end

    // what comes out of a memory, in the cycle behind its address
    logic [1:0][AW:0]   ks;
    logic [1:0]         bank_rd;
    for (genvar b = 0; b < 2; b++) begin : bank
        logic           rd, was_rd, was_good, magic;    // a word stands at m_q; one cycle ago; image b was good one cycle ago
        logic [AW:0]    k, was_k;                       // so many words have been asked for, 0, 1, 2 ... one after the other, since the last write
        logic [31:0]    size, was_q, was_crc;
        assign {ks[b], bank_rd[b]} = {k, rd};
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {rd, was_rd, k, was_k} <= '0;
            else begin
                rd <= m_ce[b] && !m_we[b]; {was_rd, was_k} <= {rd, k};
                if (m_ce[b]) k <= m_we[b] ? '0 : m_a[b] == '0 ? (AW+1)'(1) : (AW+1)'(m_a[b]) == k ? k + 1'b1 : '0;
            end
        always_ff @(posedge clk) begin
            {was_q, was_crc} <= {m_q[b], dut.crc};
            if (rd && k == 1) magic <= m_q[b] == 32'h5746_4248;
            if (rd && k == 2) size  <= m_q[b];
        end
        always_ff @(posedge clk or negedge kept_n) if (!kept_n) was_good <= 1'b0; else was_good <= dut.good[b];
        always_comb begin
            a_good: assert (!(dut.good[b] && !was_good) || (was_rd && was_k >= 8 && magic && size == 32'(was_k) << 2 && was_q == ~was_crc));
            a_keep: assert (!(m_we[b] && dut.good[b]) || (int'(dut.active) == b && open));
        end
    end
    // how the two sides belong together; proven like the others, and the way to them
    logic [1:0]         magics;
    logic [1:0][31:0]   sizes;
    for (genvar b = 0; b < 2; b++) begin : both assign {magics[b], sizes[b]} = {bank[b].magic, bank[b].size}; end
    always_comb begin
        a_state: assert (taking == (dut.code == 4'd2) && (!taking || (came == dut.n && places == dut.words)));
        a_words: assert (!(dut.code inside {4'd2, 4'd3}) || (dut.words >= 8 && dut.words <= (1 << AW) && dut.n <= dut.words && dut.words == places));
        a_count: assert (dut.code != 4'd3 || dut.n == '0 || ks[!dut.active] == dut.n);
        a_which: assert (!dut.q_v || (dut.code == 4'd3 && dut.n != '0 && bank_rd[!dut.active] && {dut.q_first, dut.q_second, dut.q_last} == {dut.n == 1, dut.n == 2, dut.n == dut.words}));
        a_seen:  assert (dut.code != 4'd3 || ((dut.n < 2 || dut.bad_magic || magics[!dut.active]) && (dut.n < 3 || dut.bad_size || sizes[!dut.active] == 32'(dut.words) << 2)));
    end
    // the sum: all ones before the first word, one step for every word that the check reads, nothing else
    logic           was_v, was_first, set, ran;     // ran: there was a cycle before this one
    logic [31:0]    old_crc, next_crc;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {was_v, was_first, set, ran} <= '0;
        else {was_v, was_first, set, ran} <= {dut.q_v, dut.q_v && ks[!dut.active] == 1, dut.code == 4'd2, 1'b1};
    always_ff @(posedge clk) {old_crc, next_crc} <= {dut.crc, dut.crc32(dut.crc, m_q[!dut.active])};
    always_comb begin
        a_first: assert (!was_first || old_crc == '1);
        a_step:  assert (set || !ran || dut.crc == (was_v ? next_crc : old_crc));
    end
endmodule
