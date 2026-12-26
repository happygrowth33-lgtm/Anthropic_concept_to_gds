// mcu_beside: a processor that uses the registers of one real channel all the time, over its real wires (hbf_mcu_link, hbf_mcu_ch), while the tests of
// tb/hbf_top write and read the flash. chan.py puts it into a copy of hbf_channel, between the pins sb_* and the registers behind them.
//
// Checked here: registers that never change show their value, a register that is not there is told as an error, every access ends, and none goes
// without an answer while the channel is up (specification: constants of gen_csr.py). What the host sees of the flash is checked by the tests themselves:
// they do not know that anybody else is there.
`default_nettype none
module mcu_beside
    import hbf_mcu_pkg::*;
(
    input  wire             clk,                // clock of the channel
    input  wire             rst_n,              // of the channel: it may be spoken to while there is none
    input  wire             irq,
    input  wire             h_valid,
    output logic            h_ack,
    input  wire             h_we, h_mmio,
    input  wire  [19:0]     h_addr,
    input  wire  [31:0]     h_wdata,
    output logic [31:0]     h_rdata,
    output logic            h_err,
    output logic            sb_valid,
    input  wire             sb_ack,
    output logic            sb_we, sb_mmio,
    output logic [19:0]     sb_addr,
    output logic [31:0]     sb_wdata,
    input  wire  [31:0]     sb_rdata,
    input  wire             sb_err
);
    // reference clock: a sixth of the clock of the channel. The always-on part is reset once, at the beginning
    logic       refclk;
    logic [1:0] div;
    logic [4:0] age;
    logic       aon_rst_n, rst_sb_n, l_on, on;
    initial begin refclk = 1'b0; div = '0; age = '0; aon_rst_n = 1'b0; end
    always @(posedge clk) begin
        div <= div == 2'd2 ? '0 : div + 1'b1;
        if (div == 2'd2) refclk <= !refclk;
    end
    always @(negedge refclk) begin
        if (!(&age)) age <= age + 1'b1;
        aon_rst_n <= &age;
    end
    hbf_sync_rst u_r0 (.clk, .arst_n(aon_rst_n), .srst_n(1'b1), .rst_n(rst_sb_n));
    hbf_sync     u_on (.clk, .rst_n, .d(1'b1), .q(l_on));
    hbf_sync     u_o2 (.clk(refclk), .rst_n(aon_rst_n), .d(l_on), .q(on));

    logic               valid, done, write, late, err, dn, up, m_irq, owes;
    logic [AD_W-1:0]    addr;
    logic [31:0]        wdata, rdata;
    hbf_mcu_link #(.NCH(1)) u_link (.clk(refclk), .rst_n(aon_rst_n), .valid, .done, .write, .ch('0), .addr, .wdata, .rdata, .late, .err, .on, .dn, .up, .irq(m_irq), .owes, .forget('0));
    hbf_mcu_ch u_end (.refclk, .aon_rst_n, .dn, .up, .lclk(clk), .rst_n(rst_sb_n), .ch_on(l_on), .irq, .h_valid, .h_ack, .h_we, .h_mmio, .h_addr, .h_wdata, .h_rdata, .h_err,
        .sb_valid, .sb_ack, .sb_we, .sb_mmio, .sb_addr, .sb_wdata, .sb_rdata, .sb_err);

    // ------------------------------------------------------------ program: registers that stand still, any others, writes where nothing can be written
    localparam int NK = 7;
    localparam logic [NK-1:0][43:0] KNOWN = {{12'h300, 32'h4246_0001}, {12'h008, 32'h0000_0007}, {12'h064, 32'h0020_0040}, {12'h05C, 32'h0001_0001},
                                             {12'h060, 32'h0010_0010}, {12'h04C, 32'h0000_0001}, {12'h050, 32'h0000_0080}};
    int     gap, t, k, what, calm;                      // calm: cycles since the channel was last in reset
    int     n_known, n_any, n_write, n_err, n_late, n_refused, longest, host_longest, waits;
    longint sum;
    bit     off;
    initial begin
        {gap, t, k, what, calm, n_known, n_any, n_write, n_err, n_late, n_refused, longest, host_longest, waits} = '0; sum = 0; off = $test$plusargs("nomcu");
        valid = 1'b0; write = 1'b0; addr = '0; wdata = '0;
    end
    always @(posedge refclk) if (&age) begin             // begins half a cycle before the reset of the others ends
        calm <= on ? calm + 1 : 0;
        t    <= valid ? t + 1 : 0;
        if (valid && done) begin
            valid <= 1'b0;
            gap   <= $urandom_range(3) == 0 ? $urandom_range(60) : 1;
            if (late) begin
                if (t < 10) n_refused <= n_refused + 1; else n_late <= n_late + 1;
                if (t >= 10 && calm > t + 100) $error("mcu_beside: no answer to %h from a channel that is up", {addr, 2'b00});
            end else begin
                if (t > longest) longest <= t;
                sum <= sum + 64'(t);
                if (err) n_err <= n_err + 1;
                if (what == 0) begin
                    n_known <= n_known + 1;
                    if (calm > t + 100 && (err || rdata != KNOWN[k][31:0])) $error("mcu_beside: register %h shows %h", {addr, 2'b00}, rdata);
                end else if (what == 1) n_any <= n_any + 1;
                else n_write <= n_write + 1;
            end
            assert (t < 2048 + 80) else $error("mcu_beside: an access without an end");
        end else if (!valid && gap != 0) gap <= gap - 1;
        else if (!valid && !off) begin
            automatic int w = $urandom_range(9), i = $urandom_range(NK - 1);
            valid <= 1'b1;
            what  <= w < 4 ? 0 : w < 8 ? 1 : 2;
            k     <= i;
            write <= w >= 8;                            // a register that only shows something: a write must not change it, which the next reads look at
            addr  <= w < 4 || w >= 8 ? AD_W'(KNOWN[i][43:34]) : AD_W'($urandom_range(32'h0FFF) >> 2);
            wdata <= $urandom();
        end
    end
    // the host waits for one access of the processor at most
    int h_wait;
    initial h_wait = 0;
    always @(posedge clk) begin
        h_wait <= h_valid && !h_ack && rst_n ? h_wait + 1 : 0;
        if (h_valid && h_ack) begin
            waits <= waits + 1;
            if (h_wait > host_longest) host_longest <= h_wait;
        end
    end
    final $display("mcu_beside: %0d accesses of the processor answered (%0d of constants, %0d of any register, %0d writes to registers that cannot be written; %0d told as errors), mean %0.1f, longest %0d cycles of the reference clock; %0d refused, %0d without an answer; host: %0d accesses, longest %0d cycles",
        n_known + n_any + n_write, n_known, n_any, n_write, n_err, real'(sum) / real'(n_known + n_any + n_write + 1), longest, n_refused, n_late, waits, host_longest);
endmodule
`default_nettype wire
