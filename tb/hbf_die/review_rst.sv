// review_rst: what two outside reviews have asked about the resets. hbf_rst, hbf_aon and the real registers of every channel
// (hbf_csr) are joined as in hbf_base_die and hbf_base_die_ch. Checks itself; test_review_rst.py starts it and counts.
//   - whoever takes the supplies away, the host with its word or the detector for however short a time: the next start does
//     not believe the RAMs (`loss`)
//   - of two or three BUCR that were answered with OKAY nothing is left out, at any distance (`many`)
//   - LOCKOUT is 0 after the first start, also when that was cut short, and outlives a reset before the tables are there (`marks`)
`timescale 1ps/1ps
`default_nettype none
module review_rst
    import hbf_mgt_pkg::*;
#(
    parameter int NCH = 2
) (
    input  wire  [15:0] half,                           // half a period of the reference clock in ps
    input  wire         go,
    output logic        done,
    output int          cases,
    output int          wrong
);
    logic refclk, lclk;
    initial begin refclk = 1'b0; lclk = 1'b0; end
    initial begin $assertoff; #50ns $asserton; end      // until the first resets have reached every register
    always begin #(half == '0 ? 16'd2500 : half) refclk = !refclk; end
    always #500 lclk = !lclk;

    // ------------------------------------------------------------ as in hbf_base_die
    logic                 por_n, resetsb_n, resetbd_n, vdd_ok;
    logic                 s_por_n, vdd_held, supplies, aon_rst_n, sb_rst_n, volt_ok, bd_off;
    logic [NCH-1:0]       rq_valid, quiet, adp_on, link_on, ch_on, phy_rst_n, adp_rst_n, link_rst_n, ch_rst_n, cold, lived, run, tables_ok, awake;
    logic [NCH-1:0][1:0]  rq_type;
    logic [NCH-1:0][2:0]  cause, part_rst_n;
    logic                 aq_valid, aq_we;
    logic [NCH-1:0]       aq_ack;
    logic [11:0]          aq_addr;
    logic [31:0]          aq_wdata, aq_rdata;
    hbf_sync_rst      u_por (.clk(refclk), .arst_n(por_n), .srst_n(1'b1), .rst_n(s_por_n));
    hbf_sync_rst      u_dip (.clk(refclk), .arst_n(vdd_ok), .srst_n(1'b1), .rst_n(vdd_held));
    hbf_sync #(.W(1)) u_vdd (.clk(refclk), .rst_n(s_por_n), .d(vdd_held), .q(supplies));
    hbf_rst #(.NCH(NCH)) u_rst (.clk(refclk), .por_n(s_por_n), .resetsb_n, .resetbd_n, .volt_ok, .aon_rst_n, .sb_rst_n, .bd_off,
        .rq_valid, .rq_type, .quiet, .part_rst_n, .adp_on, .link_on, .ch_on, .phy_rst_n, .adp_rst_n, .link_rst_n, .ch_rst_n, .cause);
    hbf_aon #(.NCH(NCH)) u_aon (.clk(refclk), .por_n(s_por_n), .rst_n(aon_rst_n), .vdd_ok(supplies), .strap('0), .chipid('0),
        .ready(), .cattrip(), .temp_range(), .rq_valid({{NCH-1{1'b0}}, aq_valid}), .rq_we({NCH{aq_we}}), .rq_addr({NCH{aq_addr}}),
        .rq_wdata({NCH{aq_wdata}}), .rq_ack(aq_ack), .rq_rdata(aq_rdata), .volt_ok, .bd_off, .ch_off(~ch_on), .ch_rst_n, .cause,
        .run, .fatal('0), .stopped('0), .tables_ok, .awake, .ch_cattrip('0), .light('0), .shutdown('0), .cold, .lived);

    // ------------------------------------------------------------ as in hbf_base_die_ch
    int                 n_rst [NCH][3];                 // resets begun of adapter, link and channel, in the clock of the channel
    logic [NCH-1:0]     was_cold;                       // what the channel was told at its last start
    logic               sb_valid, sb_we;                // to the registers of channel 0
    logic [NCH-1:0]     sb_ack, sb_err;
    logic [31:0]        sb_wdata;
    logic [19:0]        sb_addr;
    logic [NCH-1:0]     lockout;
    int                 boot;                           // cycles of the channel from its reset to good tables
    localparam logic [19:0] BUCR = 20'h014;
    for (genvar c = 0; c < NCH; c++) begin : channel
        logic rst_sb_n, rst_ch_n, rst_link_n, rst_adp_n, l_link, l_ch, l_adp;
        hbf_sync_rst u_rst_sb   (.clk(lclk), .arst_n(sb_rst_n), .srst_n(1'b1),          .rst_n(rst_sb_n));
        hbf_sync_rst u_rst_ch   (.clk(lclk), .arst_n(sb_rst_n), .srst_n(ch_rst_n[c]),   .rst_n(rst_ch_n));
        hbf_sync_rst u_rst_link (.clk(lclk), .arst_n(sb_rst_n), .srst_n(link_rst_n[c]), .rst_n(rst_link_n));
        hbf_sync_rst u_rst_adp  (.clk(lclk), .arst_n(sb_rst_n), .srst_n(adp_rst_n[c]),  .rst_n(rst_adp_n));
        hbf_sync #(.W(3)) u_part (.clk(refclk), .rst_n(aon_rst_n), .d({rst_ch_n, rst_link_n, rst_adp_n}), .q(part_rst_n[c]));
        hbf_sync u_on_ch   (.clk(lclk), .rst_n(rst_ch_n),   .d(ch_on[c]),   .q(l_ch));
        hbf_sync u_on_link (.clk(lclk), .rst_n(rst_link_n), .d(link_on[c]), .q(l_link));
        hbf_sync u_on_adp  (.clk(lclk), .rst_n(rst_adp_n),  .d(adp_on[c]),  .q(l_adp));

        // hbf_boot: good tables, and the channel runs, `boot` cycles after its reset. The gate of the die shuts at once.
        logic       c_rst_req, c_cold, c_lived, i_req, i_run, i_tables, i_awake, i_shut, k_req, k_quiet, told;
        logic [1:0] c_rst_type, i_type, k_type;
        logic [2:0] k_level;
        int         age;
        assign was_cold[c] = told;
        always_ff @(posedge lclk or negedge rst_ch_n)
            if (!rst_ch_n) age <= 0;
            else begin
                if (age < 100_000) age <= age + 1;
                if (age == 0) told <= c_cold;
            end
        hbf_sync_iso #(.W(7)) u_iso_ch (.on(l_ch), .d({!l_link, c_rst_req, c_rst_type, age >= boot, age >= boot, age >= 128}),
            .q({i_shut, i_req, i_type, i_run, i_tables, i_awake}));
        always_ff @(posedge lclk or negedge rst_ch_n)
            if (!rst_ch_n) k_level <= '0;
            else           k_level <= {i_run, i_tables, i_awake};
        always_ff @(posedge lclk or negedge rst_sb_n)
            if (!rst_sb_n) begin
                k_req <= 1'b0; k_type <= '0; k_quiet <= 1'b0;
            end else begin
                k_req   <= i_req;
                if (i_req && !k_req) k_type <= i_type;
                k_quiet <= i_shut && !l_link;
            end
        hbf_sync #(.W(3)) u_level (.clk(refclk), .rst_n(aon_rst_n), .d(k_level), .q({run[c], tables_ok[c], awake[c]}));
        hbf_sync #(.W(4)) u_rq    (.clk(refclk), .rst_n(aon_rst_n), .d({k_req, k_type, k_quiet}), .q({rq_valid[c], rq_type[c], quiet[c]}));
        hbf_sync #(.W(1), .RST(1'b1)) u_cold (.clk(lclk), .rst_n(rst_sb_n), .d(cold[c]), .q(c_cold));
        hbf_sync_rst u_lived (.clk(lclk), .arst_n(lived[c]), .srst_n(1'b1), .rst_n(c_lived));

        always @(negedge rst_adp_n)  n_rst[c][0]++;
        always @(negedge rst_link_n) n_rst[c][1]++;
        always @(negedge rst_ch_n)   n_rst[c][2]++;

        hbf_csr u_csr (.clk(lclk), .rst_n(rst_ch_n), .cold(!c_lived), .flushing(1'b0), .fl_idle(1'b1), .ad_wait(1'b0), .rd_hold(),
            .rd_none(1'b1), .rd_idle(1'b1), .m_ar_valid('0), .m_ar_ready(), .m_ar_id('0), .m_ar_addr('0), .m_ar_len('0), .m_ar_user('0),
            .m_r_valid(), .m_r_ready('1), .m_r_id(), .m_r_data(), .m_r_resp(), .m_r_last(), .m_r_user(), .m_aw_valid('0), .m_aw_ready(),
            .m_aw_id('0), .m_aw_addr('0), .m_aw_len('0), .m_aw_user('0), .m_w_valid('0), .m_w_ready(), .m_w_data('0), .m_w_last('0),
            .m_b_valid(), .m_b_ready('1), .m_b_id(), .m_b_resp(), .m_b_user(), .ao_valid(), .ao_ack(1'b0), .ao_we(), .ao_addr(), .ao_wdata(),
            .ao_rdata('0), .sb_valid(sb_valid && c == 0), .sb_ack(sb_ack[c]), .sb_we, .sb_mmio(1'b1), .sb_addr, .sb_wdata,
            .sb_rdata(), .sb_err(sb_err[c]), .rst_req(c_rst_req), .rst_type(c_rst_type), .en(), .stop_req(), .run(i_run), .shst('0),
            .fatal(1'b0), .lk_stat('0), .st_start('0), .st_copy('0), .st_safe(1'b0), .irq(), .lockout(lockout[c]), .cfg_retry_host(), .cfg_max_lvl(),
            .cfg_cecc_thr(), .cfg_batch_wait(), .cfg_max_units(), .cfg_t_collect(), .cfg_max_erase(), .cfg_wls(), .cfg_keep(),
            .cfg_rd_limit(), .cfg_lost_limit(), .cfg_tttemp(), .cfg_shut(), .cfg_period(), .cfg_step(), .cfg_prop(), .cfg_gap_min(),
            .cfg_gap_max(), .cfg_max_prog(), .light(1'b0), .severe(1'b0), .shutdown(1'b0), .ces(1'b0), .ces_clr(), .st_tj('0), .st_share('0),
            .ad_valid(), .ad_ready(1'b0), .ad_op(), .ad_a(), .ad_b(), .ad_zones(), .ad_done(1'b0), .ad_dop('0), .ad_status('0), .ad_left('0),
            .bm_req(), .bm_idx(), .bm_ack(1'b0), .bm_data('0), .bq_req(), .bq_block(), .bq_ack(1'b0), .bq_map('0), .bq_phy('0),
            .st_pec_max('0), .st_avg('0), .st_retired('0), .st_bad('0), .st_spare_min('0), .lg_req(), .lg_page(), .lg_beat(), .lg_ack(1'b0),
            .lg_data('0), .lg_none(1'b1), .lg_grade(), .lg_interval(), .lg_snap(), .lg_forget(), .lg_kind(), .lg_cause('0), .lg_count('0));
    end

    // ------------------------------------------------------------ what a host does
    task automatic check(input logic ok, input string what);
        cases++;
        if (!ok) wrong++;
        $display("  %s %s", ok ? "ok:   " : "WRONG:", what);
    endtask
    task automatic aon(input logic we, input logic [11:0] a, input logic [31:0] d, output logic [31:0] q);
        @(posedge refclk); aq_valid <= 1'b1; aq_we <= we; aq_addr <= a; aq_wdata <= d;
        do @(posedge refclk); while (!aq_ack[0]);
        aq_valid <= 1'b0; q = aq_rdata;
    endtask
    task automatic register(input logic [19:0] a, input logic [31:0] d);
        @(posedge lclk); sb_valid <= 1'b1; sb_we <= 1'b1; sb_addr <= a; sb_wdata <= d;
        do @(posedge lclk); while (!sb_ack[0]);
        sb_valid <= 1'b0;
        if (sb_err[0]) check(1'b0, "write to a register is not answered with OKAY");
    endtask
    task automatic bucr(input logic [1:0] kind);
        register(BUCR, 32'h4842_4600 | 32'(kind));
    endtask
    task automatic pulse_bd();
        resetbd_n = 1'b0; #1_500_000; resetbd_n = 1'b1;
        for (int i = 0; i < 3000 && (run != '1 || i < 100); i++) #20_000;       // 100: until run has fallen
        if (run != '1) check(1'b0, "the channels do not start");
        #2_000_000;
    endtask
    task automatic power_up();
        logic [31:0] q;
        por_n = 1'b0; resetsb_n = 1'b1; resetbd_n = 1'b1; vdd_ok = 1'b1; #200_000;
        por_n = 1'b1;
        wait (aon_rst_n); #1_000_000;
        aon(1'b1, 12'h240, 32'd1, q);
        pulse_bd();
    endtask

    // two or three requests (the third is one of type 11 if there is none), the distance in ns between the ends of the writes
    task automatic many(input logic [1:0] one, input logic [1:0] two, input logic [1:0] three, input int gap);
        int a [3], other, most; logic ok; logic [31:0] q; string s;
        power_up();
        for (int p = 0; p < 3; p++) a[p] = n_rst[0][p];
        other = n_rst[1][0] + n_rst[1][1] + n_rst[1][2];
        bucr(one);  #(gap * 1000);
        bucr(two); #(gap * 1000);
        if (three != 2'b11) bucr(three);
        #60_000_000;
        aon(1'b0, 12'h25C, '0, q);
        most = int'(one);
        if (int'(two) > most) most = int'(two);
        if (three != 2'b11 && int'(three) > most) most = int'(three);
        // One pass for all is right as long as it resets everything that was asked for. It has to be one if the last request
        // came long before the answer time of the first was over: a second one would hit a host that is back at work.
        ok = run == '1 && phy_rst_n == '1 && other == n_rst[1][0] + n_rst[1][1] + n_rst[1][2];
        for (int p = 0; p < 3; p++) ok = ok && (n_rst[0][p] > a[p]) == (most >= p);
        if ((three == 2'b11 ? gap : 2 * gap) + 500 < 400 * 2 * int'(half) / 1000) begin
            for (int p = 0; p < 3; p++) ok = ok && n_rst[0][p] <= a[p] + 1;
            ok = ok && int'(q[2:0]) == 4 + most;
        end
        s = three == 2'b11 ? "" : $sformatf(", %b", three);
        check(ok, $sformatf("BUCR %b, %b%s, %0d ns apart: resets of adapter %0d, AXI over UCIe %0d, channel %0d, the last one was %0d", one, two, s,
                            gap, n_rst[0][0] - a[0], n_rst[0][1] - a[1], n_rst[0][2] - a[2], q[2:0]));
    endtask

    // The tables take 20 us here. Set LOCKOUT soon after the start, reset before the tables are there: BUCR 10, then RESETBD_n, then
    // RESETSB_n. After the next loss of the supplies the first start lasts only `gap` ns.
    task automatic marks(input int gap);
        logic [31:0] q; int n;
        boot = 20_000;
        for (int turn = 0; turn < 2; turn++) begin
            por_n = 1'b0; resetsb_n = 1'b1; resetbd_n = 1'b1; vdd_ok = 1'b1; #200_000;
            por_n = 1'b1;
            wait (aon_rst_n); #1_000_000;
            aon(1'b1, 12'h240, 32'd1, q);
            resetbd_n = 1'b0; #1_500_000; resetbd_n = 1'b1;
            wait (ch_on == '1);
            if (turn == 1) begin
                #(gap * 1000);
                resetbd_n = 1'b0; #1_500_000; resetbd_n = 1'b1;
                wait (ch_on != '1); wait (ch_on == '1);
                #500_000;
                check(lockout == '0, $sformatf("LOCKOUT was 1, the supplies were away, the first start lasted %0d ns: %b", gap, lockout));
            end else begin
                #500_000;
                check(lockout == '0, $sformatf("LOCKOUT is 0 after the first start: %b", lockout));
                register(20'(hbf_csr_pkg::A_LOCKOUT), 32'd1);
                n = n_rst[0][2];
                bucr(2'b10);
                wait (n_rst[0][2] != n); wait (ch_on == '1); #500_000;
                check(lockout[0] && was_cold == '1, "LOCKOUT outlives BUCR 10 before the tables are there");
                resetbd_n = 1'b0; #1_500_000; resetbd_n = 1'b1; wait (ch_on == '1); #500_000;
                check(lockout[0], "LOCKOUT outlives RESETBD_n");
                resetsb_n = 1'b0; #1_500_000; resetsb_n = 1'b1; #2_000_000;
                aon(1'b1, 12'h240, 32'd1, q);
                resetbd_n = 1'b0; #1_500_000; resetbd_n = 1'b1; wait (ch_on == '1); #500_000;
                check(lockout[0] && was_cold == '1, "LOCKOUT outlives RESETSB_n");
            end
        end
        boot = 2_000;
    endtask

    typedef enum {WORD, WORD_LATE, DIP, PIN} loss_t;
    task automatic loss(input loss_t how, input int len);   // len: ps of a dip
        logic [31:0] q, kept, volts; string s; logic lost;
        power_up();
        aon(1'b0, 12'h254, '0, kept);
        check(was_cold == '1 && kept[NCH-1:0] == '1, "first start after power-up: a cold one, afterwards the tables count as good");
        case (how)
            WORD:      aon(1'b1, 12'h240, '0, q);
            WORD_LATE: begin resetbd_n = 1'b0; #2_000_000; aon(1'b1, 12'h240, '0, q); end
            DIP:       begin @(negedge refclk); vdd_ok = 1'b0; #(len) vdd_ok = 1'b1; end
            default:   resetbd_n = 1'b0;
        endcase
        #5_000_000;
        lost = how != PIN;
        aon(1'b0, 12'h254, '0, kept);
        aon(1'b0, 12'h240, '0, volts);
        resetbd_n = 1'b1; #2_000_000;
        aon(1'b1, 12'h240, 32'd1, q);
        pulse_bd();
        s = how == WORD ? "the host takes its word back" : how == WORD_LATE ? "RESETBD_n low, then the host takes its word back" :
            how == DIP ? $sformatf("vdd_ok low for %0d ps", len) : "RESETBD_n alone";
        check(was_cold == {NCH{lost}} && kept[NCH-1:0] == {NCH{!lost}} && volts[0] == !lost,
              $sformatf("%s: tables kept %b, word of the host %b, next start cold %b", s, kept[NCH-1:0], volts[0], was_cold));
    endtask

    initial begin
        done = 1'b0; cases = 0; wrong = 0;
        {aq_valid, aq_we, aq_addr, aq_wdata, sb_valid, sb_we, sb_addr, sb_wdata} = '0;
        boot = 2_000;
        {por_n, resetsb_n, resetbd_n, vdd_ok} = '0;
        for (int c = 0; c < NCH; c++) for (int p = 0; p < 3; p++) n_rst[c][p] = 0;
        wait (go);
        loss(WORD, 0);
        loss(WORD_LATE, 0);
        loss(PIN, 0);
        for (int i = 0; i < 6; i++) begin
            automatic int len [6] = '{300, 5_000, 10_000, 20_000, 30_000, 10_000_000};
            loss(DIP, len[i]);
        end
        for (int i = 0; i < 6; i++) begin
            automatic int gap [6] = '{100, 500, 1400, 2500, 4500, 12000};
            many(2'b10, 2'b00, 2'b11, gap[i]);
        end
        many(2'b10, 2'b10, 2'b11, 100);
        many(2'b10, 2'b10, 2'b11, 1400);
        many(2'b10, 2'b01, 2'b11, 1400);
        many(2'b01, 2'b00, 2'b11, 1400);
        many(2'b00, 2'b01, 2'b11, 1400);
        many(2'b00, 2'b10, 2'b11, 1400);
        many(2'b01, 2'b10, 2'b11, 1400);
        many(2'b00, 2'b10, 2'b00, 100);
        many(2'b00, 2'b01, 2'b00, 100);
        many(2'b10, 2'b01, 2'b00, 1300);
        marks(20);
        marks(150);
        done = 1'b1;
    end
endmodule
`default_nettype wire
