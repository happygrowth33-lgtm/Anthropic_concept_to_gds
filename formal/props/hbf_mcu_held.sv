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
