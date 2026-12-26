// tb_mcu_link: the serial wires between the processor of the base die and its channels (hbf_mcu_link, hbf_mcu_ch), all 16 at once.
//
// Reference, from the text of the two headers and of hbf_sbreg, not from their circuits:
//   registers   every channel has a memory of its own; an access that is answered as good was executed exactly once, with exactly this address and
//               these data, and shows what the register held at that moment; a refused one was never executed; one without an answer at most once,
//               and in its order. What stands at the port stands until the registers have answered (hbf_csr)
//   host        its requests come at any moment (hbf_sbreg: all stands until the answer). They are executed as they are, once, and answered with
//               their own data. While the processor is silent every wire of the port is the host's wire, in the same cycle
//   time        every access of the processor ends within LIMIT cycles and the frames; the host waits for one access of the processor at most
//   interrupt   a level that stands still for a while is the level that the processor sees; before the first frame the wire up rests
// Around it: channels in reset, channels whose registers never answer, a clock that stands still, resets of both sides, wires of 0 to 9 ns, clocks of
// 100 to 200 MHz and 0.25 to 1 GHz that have nothing to do with each other, synchronisers that draw lots (HBF_CDC_RANDOM).
`timescale 1ps/1ps
`default_nettype none
module tb_mcu_link;
    import hbf_mcu_pkg::*;
    parameter int NCH = 16, UP_LG = 2, LIMIT = 700, CSR_LIMIT = 2500;

    int unsigned n_err = 0, ops = 2000, n_good = 0, n_errs = 0, n_late = 0, n_refused = 0, n_host = 0, n_irq = 0, n_cut = 0, n_rst = 0, n_quiet = 0;
    int unsigned longest = 0, host_longest = 0, n_wait = 0;
    longint      sum = 0;
    bit first_only = 0;                                 // +stop: the first error ends it, for planted faults
    initial first_only = $test$plusargs("stop");
    task automatic bad(string what);
        n_err++;
        if (n_err <= 10) $display("%0t WRONG: %s", $time, what);
        if (first_only) begin $display("FAILED: 1"); $finish; end
    endtask

    // ------------------------------------------------------------ clocks and resets
    logic refclk = 0, aon_rst_n = 0;
    logic [NCH-1:0] lclk = '0, stop_clk = '0;
    logic [3:0]     base = '0;                          // four clocks for all channels: 1 GHz, 0.5, 0.25 and anything between
    int   ref_half;
    int   half [4], way_up [NCH], way_dn [NCH];
    initial begin
        void'($value$plusargs("ops=%d", ops));
        ref_half = $urandom_range(2500, 5000);
        half = '{$urandom_range(480, 520), $urandom_range(950, 1050), $urandom_range(1900, 2100), $urandom_range(600, 1900)};
        for (int c = 0; c < NCH; c++) begin
            way_up[c] = $urandom_range(1, 9000);
            way_dn[c] = $urandom_range(1, ref_half - 200);          // it leaves with the falling edge and has to be there at the next rising one
        end
        forever #(ref_half) refclk = !refclk;
    end
    for (genvar k = 0; k < 4; k++) begin : bk
        initial begin #(10 + k); forever #(half[k]) base[k] = !base[k]; end
    end
    for (genvar c = 0; c < NCH; c++) begin : ck
        always @(base[c % 4]) lclk[c] = base[c % 4] && !stop_clk[c];       // stop_clk changes only while the clock is low
    end

    // ------------------------------------------------------------ under test
    logic                 valid = 0, done, write = 0, late, err;
    logic [4:0]           ch = 0;
    logic [AD_W-1:0]      addr = 0;
    logic [31:0]          wdata = 0, rdata;
    logic [NCH-1:0]       on = '0, dn, up, irq, owes;
    hbf_mcu_link #(.NCH(NCH), .UP_LG(UP_LG), .LIMIT(LIMIT)) u_link (.clk(refclk), .rst_n(aon_rst_n), .valid, .done, .write, .ch, .addr, .wdata, .rdata, .late, .err,
        .on, .dn, .up, .irq, .owes, .forget('0));

    logic [NCH-1:0] quiet;                              // no frame has come down since the last reset
    always @(posedge refclk) if (!aon_rst_n) quiet <= '1; else quiet <= quiet & ~dn;

    for (genvar c = 0; c < NCH; c++) begin : g
        // wires
        logic dn_w = 0, up_w, up_s = 0;
        always @(dn[c]) dn_w <= #(way_dn[c]) dn[c];
        always @(up_w)  up_s <= #(way_up[c]) up_w;
        assign up[c] = up_s;
        // resets as in hbf_base_die_ch
        logic rst_sb_n, l_on, chan_rst_n = 0, s_rst;
        hbf_sync_rst u_r0 (.clk(lclk[c]), .arst_n(aon_rst_n), .srst_n(1'b1), .rst_n(rst_sb_n));
        hbf_sync_rst u_r1 (.clk(lclk[c]), .arst_n(aon_rst_n), .srst_n(chan_rst_n), .rst_n(s_rst));
        hbf_sync     u_on (.clk(lclk[c]), .rst_n(s_rst), .d(on[c]), .q(l_on));

        logic        c_irq = 0, h_valid = 0, h_ack, h_we = 0, h_mm = 0, h_err, sb_valid, sb_ack = 0, sb_we, sb_mmio, sb_err = 0;
        logic [19:0] h_addr = 0, sb_addr;
        logic [31:0] h_wdata = 0, h_rdata, sb_wdata, sb_rdata = 0;
        hbf_mcu_ch #(.UP_LG(UP_LG), .CSR_LIMIT(CSR_LIMIT)) u_end (.refclk, .aon_rst_n, .dn(dn_w), .up(up_w), .lclk(lclk[c]), .rst_n(rst_sb_n), .ch_on(l_on), .irq(c_irq),
            .h_valid, .h_ack, .h_we, .h_mmio(h_mm), .h_addr, .h_wdata, .h_rdata, .h_err, .sb_valid, .sb_ack, .sb_we, .sb_mmio, .sb_addr, .sb_wdata, .sb_rdata, .sb_err);

        // -------------------------------------------------------- registers of the channel: one request at a time, any delay, sometimes never
        logic [31:0] mem [logic [19:0]];
        int          busy = 0;
        bit          dead = 0;                          // the registers do not answer any more
        bit          slow = 0;
        logic        x_we, x_mm;                        // the request that is being served
        logic [19:0] x_a;
        logic [31:0] x_d, m_q;                          // last answer that went to the processor
        bit          m_e;
        // the port, whatever the registers do: what stands there stands until its answer, or until the channel is off
        logic        p_v = 0;
        logic [53:0] p_q = 0;
        always @(posedge lclk[c]) begin
            if (p_v && s_rst && l_on && (!sb_valid || {sb_we, sb_mmio, sb_addr} != p_q[53:32] || (sb_we && sb_wdata != p_q[31:0])))
                bad($sformatf("channel %0d: the request at the port changed before its answer", c));
            p_v <= sb_valid && !sb_ack && s_rst && l_on;
            p_q <= {sb_we, sb_mmio, sb_addr, sb_wdata};
        end
        function automatic logic [31:0] first(logic [19:0] a);
            return 32'h9E37_79B9 * (32'(a) + 32'(c) * 32'h10_0001 + 1);
        endfunction
        always @(posedge lclk[c]) begin
            sb_ack <= 0;
            if (!s_rst) begin
                busy <= 0;
                mem.delete();
            end else if (busy == 0) begin
                if (sb_valid && !sb_ack && !dead) begin
                    busy <= slow ? $urandom_range(400, 1500) : $urandom_range(2, 40);
                    {x_we, x_mm, x_a, x_d} <= {sb_we, sb_mmio, sb_addr, sb_wdata};
                end
            end else begin
                busy <= busy - 1;
                if ({x_we, x_a} != {sb_we, sb_addr} || (x_we && x_d != sb_wdata) || !sb_valid || x_mm != sb_mmio)
                    if (l_on) bad($sformatf("channel %0d: the request changed while it was served", c));
                if (busy == 1) begin
                    automatic bit          e = x_a[9:7] == 3'd5;            // no register there
                    automatic logic [31:0] q = e || x_we ? 0 : mem.exists(x_a) ? mem[x_a] : first(x_a);
                    sb_ack   <= 1;
                    sb_err   <= e;
                    sb_rdata <= q;
                    if (x_we && !e) mem[x_a] = x_d;
                    if (x_a[19:18] == 0) begin
                        {m_q, m_e} = {q, e};
                        tb_mcu_link.executed(c, x_we, x_mm, x_a[17:2], x_d);
                    end else if ({x_we, x_mm, x_a} != {h_we, h_mm, h_addr} || (x_we && x_d != h_wdata))
                        bad($sformatf("channel %0d: executed %0d %h %h, not what the host asked for", c, x_we, x_a, x_d));
                end
            end
        end

        // -------------------------------------------------------- host, as hbf_sbreg behaves: the request stands until its answer or until the channel is off
        int  h_gap = 0, h_wait = 0, well = 0;           // well: cycles since the registers were slow or silent
        bit  h_calm = 0;                                // no requests for a while
        always @(posedge lclk[c]) begin
            well <= slow || dead ? 0 : well + 1;
            if (rst_sb_n && l_on && h_ack && !(h_valid && sb_ack)) bad($sformatf("channel %0d: an answer for the host that nobody has given", c));
            if (!rst_sb_n || !l_on || h_ack) begin
                h_valid <= 0;
                h_gap   <= $urandom_range(0, 3) == 0 ? 0 : $urandom_range(1, 300);
                h_wait  <= 0;
                if (h_ack && rst_sb_n && l_on) begin
                    n_host++;
                    if (x_a[19:18] == 0) bad($sformatf("channel %0d: the host got the answer of the processor", c));
                    if (h_rdata != sb_rdata || h_err != sb_err) bad($sformatf("channel %0d: other data for the host than the registers gave", c));
                    if (h_wait > 0) begin
                        n_wait++;
                        if (h_wait > host_longest && well > h_wait + 2000) host_longest = h_wait;
                    end
                    if (well > h_wait + 2000 && h_wait > 2 * 45 + 5) bad($sformatf("channel %0d: the host waited %0d cycles", c, h_wait));
                end
            end else if (h_valid) h_wait <= h_wait + 1;
            else if (h_gap != 0)  h_gap <= h_gap - 1;
            else if (!h_calm) begin
                h_valid <= 1;
                h_we    <= 1'($urandom());
                h_mm    <= 1'($urandom());
                h_addr  <= {2'($urandom_range(1, 3)), 8'd0, 8'($urandom()), 2'b00};
                h_wdata <= $urandom();
            end
        end

        // while the processor is silent the port is the host's, in the same cycle, and the wire up rests
        always @(negedge lclk[c]) if (quiet[c] && aon_rst_n) begin
                n_quiet++;
                if (sb_valid != h_valid || sb_we != h_we || sb_mmio != h_mm || sb_addr != h_addr || sb_wdata != h_wdata || h_ack != sb_ack
                    || h_rdata != sb_rdata || h_err != sb_err || up_w) bad($sformatf("channel %0d: not transparent although no frame has come", c));
        end

        // -------------------------------------------------------- interrupt
        int since = 0;                                  // cycles of the reference clock that everything has stood still
        always @(posedge lclk[c]) if (rst_sb_n && $urandom_range(0, 1 << 12) == 0) begin c_irq <= !c_irq; end
        logic seen_irq = 0;
        always @(posedge refclk) begin
            seen_irq <= c_irq && l_on;
            since    <= !aon_rst_n || seen_irq != (c_irq && l_on) || quiet[c] || stop_clk[c] ? 0 : since + 1;
            if (since == 420) begin
                n_irq++;
                if (irq[c] != seen_irq) bad($sformatf("channel %0d: interrupt %0d, the processor sees %0d", c, seen_irq, irq[c]));
            end
            if (quiet[c] && aon_rst_n && irq[c]) bad($sformatf("channel %0d: an interrupt out of nothing", c));
        end

        // -------------------------------------------------------- what may happen to a channel
        initial begin
            repeat (5) @(posedge refclk);
            wait (aon_rst_n);
            repeat (3) @(posedge refclk);
            chan_rst_n = 1;
            repeat (6) @(posedge refclk);
            on[c] <= 1;
            forever begin
                repeat ($urandom_range(1000, 14000)) @(posedge refclk);
                case ($urandom_range(0, 9))
                    0, 1, 2: begin                      // a reset of the channel, as hbf_rst does it
                        n_cut++;
                        on[c] <= 0;
                        repeat (60) @(posedge refclk);
                        chan_rst_n = 0;
                        dead       = 0;
                        tb_mcu_link.withdrawn(c);
                        repeat ($urandom_range(5, 400)) @(posedge refclk);
                        chan_rst_n = 1;
                        repeat (10) @(posedge refclk);
                        on[c] <= 1;
                    end
                    3: begin slow = 1; repeat (3000) @(posedge refclk); slow = 0; end
                    4, 7: begin                         // the registers are silent, only a reset helps; it may come much later
                        dead = 1;
                        repeat ($urandom_range(500, 6000)) @(posedge refclk);
                        on[c] <= 0;
                        repeat (60) @(posedge refclk);
                        chan_rst_n = 0;
                        dead       = 0;
                        tb_mcu_link.withdrawn(c);
                        repeat (20) @(posedge refclk);
                        chan_rst_n = 1;
                        repeat (10) @(posedge refclk);
                        on[c] <= 1;
                    end
                    5: begin wait (!base[c % 4]); stop_clk[c] = 1; repeat ($urandom_range(10, 4000)) @(posedge refclk); wait (!base[c % 4]); stop_clk[c] = 0; end
                    6: begin dead = 1; repeat ($urandom_range(100, 6000)) @(posedge refclk); dead = 0; end       // late, but they answer
                    default: begin h_calm = !h_calm; end
                endcase
            end
        end
    end

    initial begin $assertoff; #50ns $asserton; end      // resets are levels in silicon, but edges in a simulator

    // ------------------------------------------------------------ processor
    typedef struct packed {int id; bit maybe; logic we; logic [15:0] a; logic [31:0] d;} req_t;
    req_t pend [NCH][$];                                // sent and not executed, oldest first; maybe: nobody waits for it any more, it may still come
    int   v_id [NCH];                                   // the one that was executed last
    int   ids = 0, n_after = 0;
    task automatic executed(input int c, input logic we, input logic mm, input logic [15:0] a, input logic [31:0] d);
        while (pend[c].size() != 0) begin
            automatic req_t r = pend[c].pop_front();
            if (mm && r.we == we && r.a == a && (!we || r.d == d)) begin
                v_id[c] = r.id;
                if (r.maybe) n_after++;
                return;
            end
            if (!r.maybe) break;
        end
        bad($sformatf("channel %0d: executed %0d %h %h, not what the processor asked for", c, we, a, d));
    endtask
    task automatic withdrawn(input int c);              // a reset of the channel ends what stands at the port
        automatic req_t q [$];
        foreach (pend[c][i]) if (!pend[c][i].maybe) q.push_back(pend[c][i]);
        pend[c] = q;
    endtask
    int unsigned cyc = 0;
    always @(posedge refclk) cyc <= cyc + 1;
    // state of the channels, by number
    logic [NCH-1:0] v_dead, v_slow, v_stop, v_e;
    logic [31:0] v_q [NCH];
    for (genvar c = 0; c < NCH; c++) begin : v
        assign v_dead[c] = g[c].dead;
        assign v_slow[c] = g[c].slow;
        assign v_e[c]    = g[c].m_e;
        assign v_q[c]    = g[c].m_q;
        assign v_stop[c] = stop_clk[c];
    end
    int unsigned disturbed [NCH];                       // last cycle in which something was wrong with a channel
    always @(posedge refclk) for (int c = 0; c < NCH; c++) if (v_dead[c] || v_slow[c] || v_stop[c] || !on[c] || !aon_rst_n) disturbed[c] <= cyc;

    task automatic access(input int c, input logic we, input logic [15:0] a, input logic [31:0] d);
        automatic int unsigned t0;
        automatic int id = ++ids;
        automatic bit off, owed, there;                 // there: the registers have executed it
        @(posedge refclk);
        if (!aon_rst_n) return;
        valid <= 1; write <= we; ch <= 5'(c); addr <= a; wdata <= d;
        t0 = cyc;
        @(posedge refclk);                              // here the link decides whether it asks at all; nothing has been sent yet
        if (!aon_rst_n) begin valid <= 0; return; end
        off  = c >= NCH || !on[c % NCH];
        owed = c < NCH && owes[c % NCH];
        if (!off && !owed) pend[c].push_back('{id: id, maybe: 0, we: we, a: a, d: d});
        if (!off && owed && cyc - disturbed[c] > 3500) bad($sformatf("channel %0d: owes an answer although it has been well for long", c));
        do begin
            @(posedge refclk);
            if (!aon_rst_n) begin valid <= 0; return; end
            if (cyc - t0 > LIMIT + 80) begin bad($sformatf("channel %0d: an access without an end", c)); valid <= 0; return; end
        end while (!done);
        valid <= 0;
        there = c < NCH && v_id[c % NCH] == id;
        if (cyc - t0 > longest) longest = cyc - t0;
        if (late) begin
            if (rdata != 0) bad("data with an access that has not been answered");
            if (cyc - t0 < 10) begin                    // refused
                n_refused++;
                if (!off && !owed) bad($sformatf("channel %0d: refused without a reason", c));
            end else begin
                n_late++;
                if (cyc - disturbed[c] > 200) bad($sformatf("channel %0d: no answer from a channel that was well", c));
                if (!there && pend[c].size() != 0) pend[c][$].maybe = 1;
            end
        end else begin
            if (off || owed) bad($sformatf("channel %0d: an answer although it could not be asked", c));
            else if (err) begin
                n_errs++;
                if (rdata != 0 && !(there && v_e[c])) bad($sformatf("channel %0d: data with an error", c));
                if (cyc - disturbed[c] > 200 && !(there && v_e[c])) bad($sformatf("channel %0d: error without a reason", c));
                // It stands at the port, or it was refused because an earlier one stands there: then it must never be executed.
                if (!there && pend[c].size() > 1) void'(pend[c].pop_back());
                else if (!there && pend[c].size() == 1) pend[c][0].maybe = 1;
            end else begin
                n_good++;
                sum += 64'(cyc - t0);
                if (!there) bad($sformatf("channel %0d: answered as good, but not executed", c));
                if (v_e[c]) bad($sformatf("channel %0d: an error was not told", c));
                if (rdata != (we ? 0 : v_q[c])) bad($sformatf("channel %0d: read %h, the register held %h", c, rdata, v_q[c]));
            end
        end
    endtask

    initial begin
        automatic int same = 0;                         // often the same channel several times
        for (int c = 0; c < NCH; c++) begin v_id[c] = 0; disturbed[c] = 0; end
        repeat (4) @(posedge refclk);
        @(negedge refclk) aon_rst_n = 1;
        repeat (4000) @(posedge refclk);                // the processor is held in reset: nobody notices that it is there
        for (int n = 0; n < ops; n++) begin
            automatic int c;
            if ($urandom_range(0, 7) == 0) same = $urandom_range(0, NCH - 1);
            c = $urandom_range(0, 19) == 0 ? $urandom_range(NCH, 31) : $urandom_range(0, 1) == 0 ? same : $urandom_range(0, NCH - 1);
            access(c, 1'($urandom()), {8'($urandom_range(0, 1) * $urandom()), 8'($urandom())}, $urandom());
            if ($urandom_range(0, 3) == 0) repeat ($urandom_range(1, 300)) @(posedge refclk);
            if ($urandom_range(0, 800) == 0) begin      // RESETSB_n: both ends at once
                n_rst++;
                aon_rst_n = 0;
                valid    <= 0;
                repeat (20) @(posedge refclk);
                @(negedge refclk) aon_rst_n = 1;
                for (int k = 0; k < NCH; k++) pend[k].delete();
                if ($urandom_range(0, 1) == 0) repeat (2000) @(posedge refclk);
            end
        end
        $display("%0d accesses of the processor: %0d good (mean %0.1f cycles of the reference clock), %0d with an error, %0d without an answer (%0d executed later), %0d refused, longest %0d cycles",
                 ops, n_good, real'(sum) / real'(n_good), n_errs, n_late, n_after, n_refused, longest);
        $display("%0d accesses of the host, longest wait %0d cycles of lclk; %0d interrupt levels compared, %0d resets of channels, %0d of the always-on part, %0d edges compared in silence",
                 n_host, host_longest, n_irq, n_cut, n_rst, n_quiet);
        if (ops >= 300) if (n_good < ops / 2 || n_late == 0 || n_refused == 0 || n_errs == 0 || n_host < ops || n_irq < 50) bad("the test has not met what it is for");
        if (n_err == 0) $display("PASSED"); else $display("FAILED: %0d", n_err);
        $finish;
    end
endmodule
`default_nettype wire
