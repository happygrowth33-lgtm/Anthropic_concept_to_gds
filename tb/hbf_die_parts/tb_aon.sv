// tb_aon: hbf_die_aon as RTL beside its netlist (hbf_die_aon_gl), the same inputs for both, every output compared before each edge
// of the clock. The channels are small models with random delays: resets follow, requests stand until they are answered, levels move.
// Quiet and wild times take turns: READY and CATTRIP need all channels up at once, the paths of the resets need the opposite.
//   +cycles=<n>    default 1,000,000
`timescale 1ns/1ps
`default_nettype none
module tb_aon;
    import hbf_die_pkg::*;
    localparam int NCH = 16, FAR = 8;
    logic clk = 1'b0; always #5 clk = !clk;

    // The first reset is an edge: in a netlist a reset acts at its edge and at ticks of the register's own gated clock only.
    logic por_n = 1'b1, vdd_ok = 1'b1, resetsb_n = 1'b1, resetbd_n = 1'b1;
    logic [3:0] strap = 4'h5; logic [2:0] chipid = 3'd2; logic [7:0] tj = 8'd80;
    rsp_t [FAR-1:0] l_rsp, r_rsp;
    logic [1:0] ready, cattrip; logic [1:0][1:0] temp_range;
    all_t [1:0] l_all, r_all; cmd_t [1:0][FAR-1:0] l_cmd, r_cmd;
    hbf_die_aon u_rtl (.clk, .por_n, .vdd_ok, .resetsb_n, .resetbd_n, .strap, .chipid, .tj, .ready(ready[0]), .cattrip(cattrip[0]), .temp_range(temp_range[0]),
                       .l_all(l_all[0]), .l_cmd(l_cmd[0]), .l_rsp, .r_all(r_all[0]), .r_cmd(r_cmd[0]), .r_rsp);
    hbf_die_aon_gl u_gl (.clk, .por_n, .vdd_ok, .resetsb_n, .resetbd_n, .strap, .chipid, .tj, .ready(ready[1]), .cattrip(cattrip[1]), .temp_range(temp_range[1]),
                       .l_all(l_all[1]), .l_cmd(l_cmd[1]), .l_rsp, .r_all(r_all[1]), .r_cmd(r_cmd[1]), .r_rsp);

    // ------------------------------------------------------------ channels, k = 0..7 left, 8..15 right
    int cycle = 0;
    cmd_t [NCH-1:0] cmd; rsp_t [NCH-1:0] rsp;
    assign cmd = {r_cmd[0], l_cmd[0]};
    assign {r_rsp, l_rsp} = rsp;
    int unsigned wait_rst [NCH][3], wait_quiet [NCH], wait_run [NCH];
    int  busy = 200;                                                        // how lively everything is, per mille
    bit  calm = 1'b1;
    function automatic bit hit(int pm); return int'($urandom_range(999)) < pm; endfunction
    function automatic bit one_in(int n); return $urandom_range(n - 1) == 0; endfunction
    always @(posedge clk) begin
        cycle <= cycle + 1;
        if (one_in(8000)) begin busy <= $urandom_range(5, 900); calm <= hit(500); end
        for (int c = 0; c < NCH; c++) begin
            automatic logic [2:0] want = {cmd[c].ch_rst_n, cmd[c].link_rst_n, cmd[c].adp_rst_n};
            for (int p = 0; p < 3; p++)                                     // a part follows its reset after some cycles
                if (rsp[c].part_rst_n[p] == want[p]) wait_rst[c][p] <= $urandom_range(12);
                else if (wait_rst[c][p] == 0) rsp[c].part_rst_n[p] <= want[p];
                else wait_rst[c][p] <= wait_rst[c][p] - 1;
            if (cmd[c].link_on || hit(busy / 20)) begin rsp[c].quiet <= 1'b0; wait_quiet[c] <= hit(5) ? 1500 : $urandom_range(300); end
            else if (wait_quiet[c] == 0) rsp[c].quiet <= 1'b1;
            else wait_quiet[c] <= wait_quiet[c] - 1;
            if (!cmd[c].ch_rst_n) begin
                {rsp[c].run, rsp[c].stopped, rsp[c].fatal, rsp[c].shutdown, rsp[c].awake} <= '0; wait_run[c] <= $urandom_range(1500);
            end else if (wait_run[c] != 0) wait_run[c] <= wait_run[c] - 1;
            else begin
                rsp[c].run <= !(rsp[c].stopped || rsp[c].fatal); rsp[c].tables_ok <= hit(990);
                rsp[c].awake <= rsp[c].awake || hit(100);
                if (one_in(calm ? 100_000 : 4000)) rsp[c].fatal <= !rsp[c].fatal;
                if (one_in(!calm ? 2000 : rsp[c].stopped ? 300 : 100_000)) rsp[c].stopped <= !rsp[c].stopped;
                if (one_in(60_000)) rsp[c].shutdown <= 1'b1;                // lasts until the next reset of the channel
            end
            if (one_in(3000)) rsp[c].light <= !rsp[c].light;
            if (rsp[c].shutdown || one_in(rsp[c].cattrip ? 500 : 20_000)) rsp[c].cattrip <= rsp[c].shutdown || !rsp[c].cattrip;
            if (rsp[c].rq_valid ? hit(300) : one_in(calm ? 60_000 : 6000)) begin rsp[c].rq_valid <= !rsp[c].rq_valid; if (!rsp[c].rq_valid) rsp[c].rq_type <= 2'($urandom()); end
            if (rsp[c].aq_valid) begin if (cmd[c].aq_ack) rsp[c].aq_valid <= 1'b0; end
            else if (hit(busy / 4)) begin
                rsp[c].aq_valid <= 1'b1; rsp[c].aq_we <= hit(300); rsp[c].aq_wdata <= $urandom();
                case ($urandom_range(9))                                    // mostly offsets that exist
                    0: rsp[c].aq_addr <= 12'($urandom()) & (calm ? 12'h1FF : 12'hFFF);
                    1, 2: begin rsp[c].aq_addr <= 12'h240; rsp[c].aq_wdata <= {31'($urandom()), calm || hit(970)}; end
                    3, 4: rsp[c].aq_addr <= 12'h244 + 12'(4 * $urandom_range(6));
                    5: rsp[c].aq_addr <= 12'h200 + 12'(4 * $urandom_range(8));
                    default: rsp[c].aq_addr <= 12'(4 * $urandom_range(40));
                endcase
            end
        end
        if (cycle == 10) {por_n, vdd_ok, resetsb_n, resetbd_n} <= '0;
        else if (cycle > 40) begin                                          // pins: seldom, short and long pulses
            por_n     <= por_n     ? !one_in(calm ? 400_000 : 120_000) : hit(100);
            vdd_ok    <= vdd_ok    ? !one_in(calm ? 400_000 : 60_000) : hit(50);
            resetsb_n <= resetsb_n ? !one_in(calm ? 400_000 : 40_000) : hit(20);
            resetbd_n <= resetbd_n ? !one_in(calm ? 40_000 : 20_000) : hit(20);
        end
        if (one_in(3000)) {strap, chipid} <= 7'($urandom());
        if (hit(20)) tj <= tj + 8'($urandom_range(2)) - 8'd1;
    end

    // The assertion a_trip of hbf_aon (CATTRIP is high as long as the shutdown lasts), counted here instead of stopping the run: as it
    // stands there, and without the one cycle in which the start ends. CATTRIP is low during the start and can only follow a cycle later.
    logic       booted_q = 1'b0; logic [1:0] tr_1 = '0, tr_2 = '0;
    int         trip_all = 0, trip_later = 0;
    always @(posedge clk) begin
        booted_q <= u_rtl.u_aon.booted; tr_1 <= temp_range[0]; tr_2 <= tr_1;
        if (cycle > 14 && u_rtl.aon_rst_n && !u_rtl.bd_off && u_rtl.u_aon.booted && tr_2 == 2'd3 && temp_range[0] == 2'd3 && !cattrip[0]) begin
            trip_all++; trip_later += 32'(booted_q);
        end
    end

    // ------------------------------------------------------------ comparison, just before every edge
    int bad = 0, acks = 0, resets = 0, ups = 0, trips = 0, hot = 0, n = 1_000_000;
    logic was_ready = 1'b0, was_on = 1'b0, was_trip = 1'b0;
    task automatic compare();
        automatic all_t [1:0] a = l_all, b = r_all;
        automatic bit ack = 1'b0;
        for (int c = 0; c < NCH; c++) ack |= cmd[c].aq_ack;
        if (!ack) begin a[0].aq_rdata = '0; a[1].aq_rdata = '0; b[0].aq_rdata = '0; b[1].aq_rdata = '0; end     // read data count with an answer
        if (a[0] !== a[1] || b[0] !== b[1] || l_cmd[0] !== l_cmd[1] || r_cmd[0] !== r_cmd[1] || ready[0] !== ready[1] || cattrip[0] !== cattrip[1] || temp_range[0] !== temp_range[1]) begin
            bad++; if (bad < 6) $display("%0t: all %h cmd %h pins %b", $time, a[0] ^ a[1], {r_cmd[0] ^ r_cmd[1], l_cmd[0] ^ l_cmd[1]}, {ready, cattrip, temp_range[0] ^ temp_range[1]});
        end
    endtask
    initial begin
        void'($value$plusargs("cycles=%d", n));
        rsp = '0;
        for (int c = 0; c < NCH; c++) begin wait_quiet[c] = 0; wait_run[c] = 0; for (int p = 0; p < 3; p++) wait_rst[c][p] = 0; end
    end
    always @(clk) begin
        #4.5 if (cycle > 14) compare();
        if (clk) begin
            for (int c = 0; c < NCH; c++) acks += 32'(cmd[c].aq_ack);
            ups += 32'(ready[0] && !was_ready); was_ready = ready[0];
            trips += 32'(cattrip[0] && !was_trip); was_trip = cattrip[0]; hot += 32'(temp_range[0] == 2'd3);
            resets += 32'(!cmd[3].ch_rst_n && was_on); was_on = cmd[3].ch_rst_n;
            if (cycle >= n) begin
                $display("%s: %0d differences in %0d cycles; %0d register accesses, %0d resets of channel 4, READY %0d times, CATTRIP %0d times, shutdown for %0d cycles; a_trip fires %0d times, %0d of them not at the end of the start",
                         bad != 0 ? "FAILED" : acks < 1000 || resets < 5 || ups < 3 || trips < 3 || hot < 100 ? "TOO LITTLE HAPPENED" : "passed", bad, cycle, acks, resets, ups, trips, hot, trip_all, trip_later);
                $finish;
            end
        end
    end
endmodule
`default_nettype wire
