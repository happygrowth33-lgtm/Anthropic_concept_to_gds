// hbf_mcu_ch: end of the processor's wires in the strip of a channel (hbf_base_die_ch). It stands between hbf_sbreg and the register port of
// hbf_channel and lets the processor use that port when the host does not.
//
// While no frame comes down, every wire of the host's way passes unchanged and in the same cycle. The processor waits until no request of the host
// stands; a request of the host that comes during one of the processor's waits for its end, some 20 cycles. Neither ever takes a request back.
// Resets: those of the sideband, on both sides, as for the always-on registers (u_aq in hbf_base_die_ch).
`default_nettype none
module hbf_mcu_ch
    import hbf_mcu_pkg::*;
#(
    parameter int UP_LG     = 2,                // a bit of the wire up lasts 2**UP_LG cycles: nobody knows the phase in which it arrives
    parameter int CSR_LIMIT = 65_536            // cycles of lclk that the registers of the channel have for an answer, as in hbf_sbreg
) (
    // reference clock
    input  wire             refclk,
    input  wire             aon_rst_n,
    input  wire             dn,                 // leaves the middle of the die with the falling edge, like all that a channel samples with refclk
    output logic            up,
    // lclk
    input  wire             lclk,
    input  wire             rst_n,              // reset of the sideband in lclk
    input  wire             ch_on,              // the channel may be spoken to (hbf_rst), in lclk
    input  wire             irq,                // interrupt level of the channel
    // from hbf_sbreg
    input  wire             h_valid,            // stands until h_ack
    output logic            h_ack,
    input  wire             h_we,
    input  wire             h_mmio,
    input  wire  [19:0]     h_addr,
    input  wire  [31:0]     h_wdata,
    output logic [31:0]     h_rdata,
    output logic            h_err,
    // to hbf_channel
    output logic            sb_valid,
    input  wire             sb_ack,             // one cycle, with sb_rdata and sb_err
    output logic            sb_we,
    output logic            sb_mmio,
    output logic [19:0]     sb_addr,
    output logic [31:0]     sb_wdata,
    input  wire  [31:0]     sb_rdata,
    input  wire             sb_err
);
    localparam int DN_RD = 1 + AD_W, DN_WR = DN_RD + 32;    // bits behind the start bit
    localparam int UP_MAX = 1 + 2 + 1 + 32;

    // ------------------------------------------------------------ frames that come down
    logic                       rx, q_valid, q_done, used;
    logic [$clog2(DN_WR)-1:0]   rx_n;
    logic [DN_WR-1:0]           rx_d;                       // [0] write, address, data: complete when q_valid stands
    logic                       rx_we;
    logic [32:0]                q_a;                        // {error, data}
    assign rx_we = rx_n == '0 ? dn : rx_d[0];
    always_ff @(posedge refclk or negedge aon_rst_n)
        if (!aon_rst_n) begin
            rx <= 1'b0; rx_n <= '0; q_valid <= 1'b0; used <= 1'b0;
        end else begin
            if (!rx) begin
                rx   <= dn;
                rx_n <= '0;
            end else begin
                rx_n <= rx_n + 1'b1;
                if (int'(rx_n) == (rx_we ? DN_WR : DN_RD) - 1) begin
                    rx      <= 1'b0;
                    q_valid <= 1'b1;
                end
            end
            if (q_done) q_valid <= 1'b0;
            used <= used || dn;
        end
    always_ff @(posedge refclk) if (rx) rx_d[rx_n] <= dn;

    // ------------------------------------------------------------ into lclk and back
    logic               m_valid, m_ack, m_we;
    logic [AD_W-1:0]    m_addr;
    logic [31:0]        m_wdata;
    logic [32:0]        m_a;
    logic [DN_WR-1:0]   m_q;                                // {data, address, write}
    hbf_sync_req #(.QW(DN_WR), .AW(33)) u_req (.s_clk(refclk), .s_rst_n(aon_rst_n), .s_valid(q_valid), .s_q(rx_d), .s_done(q_done), .s_a(q_a),
        .d_clk(lclk), .d_rst_n(rst_n), .d_valid(m_valid), .d_q(m_q), .d_ack(m_ack), .d_a(m_a));

    // ------------------------------------------------------------ one of two at the register port
    // mine: the port belongs to the processor. A request of the host that has come in the meantime follows in the cycle after the answer.
    logic                           mine, asks, c_ack, late;
    logic [$clog2(CSR_LIMIT+1)-1:0] lim;
    hbf_sync_iso #(.W(1)) u_iso_ack (.on(ch_on), .d(sb_ack), .q(c_ack));
    assign sb_valid = mine ? asks    : h_valid;
    assign sb_we    = mine ? m_we    : h_we;
    assign sb_mmio  = mine ? 1'b1    : h_mmio;
    assign sb_addr  = mine ? 20'({m_addr, 2'b00}) : h_addr;
    assign sb_wdata = mine ? m_wdata : h_wdata;
    assign h_ack    = sb_ack && !mine;
    assign h_rdata  = sb_rdata;
    assign h_err    = sb_err;
    // An answer, a channel that is gone, or none for too long: then the request stands on, for the registers see each one until they have answered,
    // and every further one of the processor is refused until then. The host is in the same position: its own requests would not be answered either.
    // So what stands at the port is a copy: the wires of a request that is refused must not move the one before it.
    always_ff @(posedge lclk) if (!mine) {m_wdata, m_addr, m_we} <= m_q;
    assign m_ack    = m_valid && ((mine && asks && !late && (c_ack || int'(lim) == CSR_LIMIT)) || late || !ch_on);
    assign m_a      = {!(mine && asks && !late && c_ack && !sb_err), sb_rdata & {32{mine && c_ack && !late}}};
    always_ff @(posedge lclk or negedge rst_n)
        if (!rst_n) begin
            {mine, asks, late, lim} <= '0;
        end else begin
            lim <= mine && asks && !late ? lim + 1'b1 : '0;
            if (!ch_on || (asks && c_ack)) {mine, asks, late} <= '0;
            else if (mine && asks && int'(lim) == CSR_LIMIT) late <= 1'b1;
            else if (!mine && m_valid && !m_ack && !h_valid) {mine, asks} <= '1;
        end

    // ------------------------------------------------------------ frames that go up
    logic                           c_irq, irq_l, irq_r, told, tx;
    logic [$clog2(UP_MAX)-1:0]      tx_n;                   // bits that are left
    logic [UP_LG-1:0]               tx_p;
    logic [UP_MAX-1:0]              tx_d;
    hbf_sync_iso #(.W(1)) u_iso_irq (.on(ch_on), .d(irq), .q(c_irq));
    always_ff @(posedge lclk or negedge rst_n)
        if (!rst_n) irq_l <= 1'b0;
        else        irq_l <= c_irq;
    hbf_sync u_irq (.clk(refclk), .rst_n(aon_rst_n), .d(irq_l), .q(irq_r));
    logic go_ans, go_irq, owed;                             // owed: the answer has come while a frame was on its way
    logic tx_rest;                                          // between two frames the wire rests for one bit
    assign go_ans = (q_done || owed) && !tx && !tx_rest;
    assign go_irq = used && irq_r != told && !q_done && !owed && !tx && !tx_rest;
    always_ff @(posedge refclk or negedge aon_rst_n)
        if (!aon_rst_n) begin
            {tx, tx_n, tx_p, tx_rest, told, owed, up} <= '0;
        end else begin
            up <= tx && tx_d[0];
            if (go_ans)      owed <= 1'b0;
            else if (q_done) owed <= 1'b1;
            if (go_irq) told <= irq_r;
            tx_p <= tx || tx_rest ? tx_p + 1'b1 : '0;
            if (go_ans || go_irq) begin
                tx   <= 1'b1;
                tx_n <= go_irq ? 6'd3 - 6'd1 : rx_d[0] ? 6'd4 - 6'd1 : 6'(UP_MAX - 1);
            end else if (tx && &tx_p) begin
                tx_n <= tx_n - 1'b1;
                if (tx_n == '0) {tx, tx_rest} <= 2'b01;
            end else if (tx_rest && &tx_p) tx_rest <= 1'b0;
        end
    always_ff @(posedge refclk)
        if (go_irq)          tx_d <= UP_MAX'({irq_r ? K_IRQ1 : K_IRQ0, 1'b1});
        else if (go_ans)     tx_d <= {q_a[31:0], q_a[32], rx_d[0] ? K_DONE : K_DATA, 1'b1};
        else if (tx && &tx_p) tx_d <= tx_d >> 1;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic armed;                                            // not the random values before the first reset
    initial armed = 1'b0;
    always @(posedge refclk) if (!aon_rst_n) armed <= 1'b1;
    a_one:  assert property (@(posedge refclk) disable iff (!aon_rst_n || !armed) dn && !rx |-> !q_valid && !owed) else $error("a frame came before the answer to the last one");
    a_host: assert property (@(posedge lclk) disable iff (!rst_n || !armed) h_valid && !mine |=> !mine) else $error("the host lost the port");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
