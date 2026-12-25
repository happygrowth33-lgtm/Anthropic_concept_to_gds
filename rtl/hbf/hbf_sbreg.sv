// hbf_sbreg: registers of one channel through the UCIe sideband (5.8, 5.9), and its interrupt.
//
// Sits on the sideband words between adapter and PHY and passes the adapter's messages on. Lives in the reset
// domain sb: it works before the main link is up, before the other voltages are there and while the rest
// of the channel is in reset. In the layout it belongs to the always-on supply.
//
//   configuration read/write (always-on registers)  -> aq_*, to hbf_aon; 0x300..0x3FF are answered here
//   memory read/write (MMIO registers)              -> sb_*, to hbf_csr
// Always-on registers wanted over the main band (ao_*, hbf_csr) take turns with the sideband here.
//
// Requests are served one after the other, 64 bits as two accesses, low half first. A write of less than a whole word
// is made of a read and a write, because the registers have no byte enables; the bytes that are not written keep
// their value, and the flags in them that a write could clear are left alone. Every sound request gets one
// completion: "unsupported request" for an address, an alignment or an opcode that does not exist and for data marked
// as wrong; "completer abort" if the channel is in reset or does not answer in time. Damaged packets are dropped.
//
// MADDR (5.9.1.4) says where the 4 KiB with the MMIO registers of this channel begin, so that a host can lay the
// registers of all channels one behind the other. It counts for the packets of the sideband only: a command over the
// main band reaches just this one channel anyway. This is our reading, the specification has no formula.
//
// The interrupt goes to the other die as a message with its level, at every change and every IRQ_REPEAT cycles,
// because the sideband has no retry: a lost message is made up for by the next one.
`default_nettype none
module hbf_sbreg
    import hbf_sbreg_pkg::*;
#(
    parameter int IRQ_REPEAT = 65_536,                  // cycles
    parameter int CSR_LIMIT  = 65_536                   // cycles hbf_csr has for an answer
) (
    input  wire                     clk,                // clock of the RDI
    input  wire                     rst_n,              // reset domain sb
    input  wire                     adp_on,             // adapter / channel is connected; in clk
    input  wire                     ch_on,

    // adapter, its sideband words at the RDI
    input  wire  [31:0]             a_lp_cfg,
    input  wire                     a_lp_cfg_vld,
    output logic                    a_pl_cfg_crd,
    output logic [31:0]             a_pl_cfg,
    output logic                    a_pl_cfg_vld,
    input  wire                     a_lp_cfg_crd,
    // PHY
    output logic [31:0]             r_lp_cfg,
    output logic                    r_lp_cfg_vld,
    input  wire                     r_pl_cfg_crd,
    input  wire  [31:0]             r_pl_cfg,
    input  wire                     r_pl_cfg_vld,
    output logic                    r_lp_cfg_crd,

    // MMIO registers (hbf_csr): all stands until sb_ack. sb_mmio is always 1, see errata 1
    output logic                    sb_valid,
    input  wire                     sb_ack,             // one cycle, with sb_rdata and sb_err
    output logic                    sb_we,
    output logic                    sb_mmio,
    output logic [19:0]             sb_addr,            // byte offset
    output logic [31:0]             sb_wdata,
    input  wire  [31:0]             sb_rdata,
    input  wire                     sb_err,             // no such register
    // always-on registers for the main band (hbf_csr): all stands until ao_ack
    input  wire                     ao_valid,
    output logic                    ao_ack,             // one cycle, with ao_rdata
    input  wire                     ao_we,
    input  wire  [11:0]             ao_addr,
    input  wire  [31:0]             ao_wdata,
    output logic [31:0]             ao_rdata,
    // to hbf_aon, through an hbf_sync_req: all stands until aq_ack
    output logic                    aq_valid,
    input  wire                     aq_ack,             // one cycle, with aq_rdata
    output logic                    aq_we,
    output logic [11:0]             aq_addr,
    output logic [31:0]             aq_wdata,
    input  wire  [31:0]             aq_rdata,

    input  wire                     irq,                // level of hbf_csr
    input  wire  [7:0][31:0]        lk_stat,            // state of the link, registers 0x300, 0x304 .. 0x31C
    output logic                    ev_bad              // a packet was dropped: a register packet with damaged data, or one that hbf_sbreg_mux says is void
);
    // ------------------------------------------------------------ what comes from parts that may be in reset
    logic              c_sb_ack, c_ao_valid, c_irq;
    hbf_sync_iso #(.W(3)) u_iso_ch (.on(ch_on), .d({sb_ack, ao_valid, irq}), .q({c_sb_ack, c_ao_valid, c_irq}));

    // ------------------------------------------------------------ packets
    logic        t_valid, t_done, t_irq, x_valid, x_pop, x_bad;
    logic [63:0] t_head, t_data, x_head, x_data;
    hbf_sbreg_mux u_mux (.clk, .rst_n, .adp_on, .a_lp_cfg, .a_lp_cfg_vld, .a_pl_cfg_crd, .a_pl_cfg, .a_pl_cfg_vld, .a_lp_cfg_crd,
        .r_lp_cfg, .r_lp_cfg_vld, .r_pl_cfg_crd, .r_pl_cfg, .r_pl_cfg_vld, .r_lp_cfg_crd,
        .t_valid, .t_head, .t_data, .t_done, .x_valid, .x_head, .x_data, .x_pop, .x_bad);

    // ------------------------------------------------------------ requests of the sideband
    typedef enum logic [2:0] {T_IDLE, T_LOOK, T_LOW, T_HIGH, T_SEND} tstate_t;
    localparam int LIM_W = $clog2(CSR_LIMIT + 1);
    localparam logic [11:0] AQ_MADDR = 12'h010;
    tstate_t            ts;
    sb_hdr_t            h;
    logic [63:0]        d;                              // data of a write, then the answer to a read
    logic [2:0]         sc;
    logic               wide, wr, cfg, good;            // cfg: always-on registers
    logic               sound, high;                    // high: the second half of a wide access is under way
    logic               stuck;                          // hbf_csr still owes an answer nobody waits for any more
    logic [LIM_W-1:0]   lim;
    logic               t_req, t_ack, m_req, m_end;
    logic [11:0]        t_addr;
    logic [19:12]       maddr;                          // a copy of MADDR: every write to it comes along here
    logic [3:0]         be;                             // of this half
    logic               part, merged;                   // it writes less than the word: read first; that is done
    logic [31:0]        keep;                           // what the other bytes shall keep
    assign wide   = h.op[3];
    assign wr     = h.op[0];
    assign cfg    = h.op[2:1] == 2'b10;
    assign sound  = sb_data_ok(h, d);
    assign good   = (cfg || h.op[2:1] == 2'b00) && !h.ep && h.addr[23:20] == SB_SPACE
                    && h.addr[1:0] == 2'b00 && !(wide && h.addr[2])
                    && (cfg ? h.addr[19:10] == '0 : h.addr[19:12] == maddr);
    assign x_pop  = ts == T_IDLE && x_valid;
    assign high   = ts == T_HIGH;
    assign be     = high ? h.be[7:4] : h.be[3:0];
    assign part   = wr && be != 4'hF;
    assign t_req  = (ts == T_LOW || ts == T_HIGH) && cfg && !t_ack;
    assign t_addr = {h.addr[11:3], h.addr[2] || high, 2'b00};
    // An answer, a channel that is gone, or none for too long. A late answer does no harm: the next access waits for it.
    assign m_req  = (ts == T_LOW || ts == T_HIGH) && !cfg;
    assign m_end  = m_req && (!ch_on || stuck || c_sb_ack || lim == LIM_W'(CSR_LIMIT));

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ts <= T_IDLE; sc <= SC_OK; lim <= '0; stuck <= 1'b0; sb_valid <= 1'b0; ev_bad <= 1'b0; merged <= 1'b0;
        end else begin
            ev_bad <= x_bad;
            lim    <= m_req && !m_end ? lim + 1'b1 : '0;
            case (ts)
                T_IDLE: if (x_valid) ts <= T_LOOK;
                T_LOOK: begin
                    merged <= 1'b0;
                    sc <= good ? SC_OK : SC_UR;
                    ts <= good ? T_LOW : T_SEND;
                    if (!sound || !sb_is_req(h.op)) begin       // damaged, or a completion that nobody has asked for
                        ts     <= T_IDLE;
                        ev_bad <= x_bad || !sound;
                    end
                end
                T_LOW, T_HIGH: if (cfg ? t_ack : m_end) begin
                    merged <= part && !merged && be != '0;      // then the same half once more, now to write
                    if (!part || merged || be == '0) ts <= wide && !high ? T_HIGH : T_SEND;
                    if (!cfg && (!ch_on || stuck || !c_sb_ack)) begin sc <= SC_CA; ts <= T_SEND; end
                    else if (!cfg && sb_err)                    begin sc <= SC_UR; ts <= T_SEND; end
                end
                default: if (t_done && !t_irq) ts <= T_IDLE;
            endcase
            // hbf_csr sees one request at a time, and each until it has answered or is reset
            if (!ch_on || c_sb_ack)                sb_valid <= 1'b0;
            else if (m_req && !stuck && !m_end)    sb_valid <= 1'b1;
            if (!ch_on || c_sb_ack)                stuck <= 1'b0;
            else if (m_req && lim == LIM_W'(CSR_LIMIT)) stuck <= 1'b1;
        end
    always_ff @(posedge clk) begin
        if (x_pop) begin
            h <= x_head;
            d <= x_data;
        end else if ((!wr || (part && !merged)) && (ts == T_LOW || ts == T_HIGH) && (cfg ? t_ack : c_sb_ack))
            for (int i = 0; i < 4; i++) if (!wr || !be[i])
                if (high) d[32 + 8*i +: 8] <= keep[8*i +: 8];
                else      d[8*i +: 8]      <= keep[8*i +: 8];
        if (!sb_valid) begin
            sb_we    <= wr && (!part || merged);
            sb_addr  <= {8'd0, h.addr[11:3], h.addr[2] || high, 2'b00};
            sb_wdata <= high ? d[63:32] : d[31:0];
        end
    end
    assign sb_mmio = 1'b1;
    // Reading a flag and writing it back must not clear one that has come up in between, nor one that was seen here only.
    always_comb begin
        keep = cfg ? ao_rdata : sb_rdata;
        if (wr && !cfg && sb_addr[11:0] == hbf_csr_pkg::A_ISTAT) keep    = '0;      // write 1 to clear
        if (wr && !cfg && sb_addr[11:0] == hbf_csr_pkg::A_TMON)  keep[0] = 1'b1;    // CES: write 0 to clear
    end

    // ------------------------------------------------------------ always-on registers: sideband and main band
    typedef enum logic [1:0] {A_IDLE, A_WAIT, A_ACK, A_GAP} astate_t;
    astate_t as;
    logic    a_main;                                    // this access came over the main band
    logic    a_void;                                    // whoever wanted it has been reset since
    logic    a_here;                                    // 0x300..0x3FF
    assign a_here = aq_addr[11:8] == 4'h3;
    assign t_ack  = as == A_GAP && !a_main;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            as <= A_IDLE; a_main <= 1'b0; a_void <= 1'b0; aq_valid <= 1'b0; ao_ack <= 1'b0; maddr <= '0;
        end else begin
            ao_ack <= 1'b0;
            if (aq_valid && aq_ack && aq_we && aq_addr == AQ_MADDR) maddr <= aq_wdata[19:12];
            if (!ch_on) a_void <= 1'b1;
            case (as)
                A_IDLE: if (t_req || c_ao_valid) begin
                    as       <= A_WAIT;
                    a_main   <= !t_req;
                    a_void   <= !ch_on;
                    aq_valid <= (t_req ? t_addr[11:8] : ao_addr[11:8]) != 4'h3;
                end
                A_WAIT: if (a_here || aq_ack) begin
                    as       <= A_ACK;
                    aq_valid <= 1'b0;
                end
                A_ACK: begin
                    as     <= A_GAP;
                    ao_ack <= a_main && !a_void && ch_on;
                end
                default: as <= A_IDLE;                  // the acknowledge is seen, the request falls after this cycle
            endcase
        end
    always_ff @(posedge clk) begin
        if (as == A_IDLE) begin
            aq_we    <= t_req ? wr && (!part || merged) : ao_we;
            aq_addr  <= t_req ? t_addr : ao_addr;
            aq_wdata <= t_req ? (high ? d[63:32] : d[31:0]) : ao_wdata;
        end
        if (as == A_WAIT) ao_rdata <= !a_here ? aq_rdata : aq_addr[7:5] == '0 ? lk_stat[aq_addr[4:2]] : '0;
    end

    // ------------------------------------------------------------ to send: completions first, then the interrupt
    localparam int REP_W = $clog2(IRQ_REPEAT);
    logic [REP_W-1:0] rep;
    logic             lvl, sent, due;                   // level now, level the other die knows or will know
    sb_hdr_t          th;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rep <= '0; lvl <= 1'b0; sent <= 1'b0; due <= 1'b0; t_valid <= 1'b0; t_irq <= 1'b0;
        end else begin
            lvl <= c_irq;
            rep <= rep + 1'b1;
            if (lvl != sent || rep == REP_W'(IRQ_REPEAT - 1)) due <= 1'b1;
            if (t_valid) begin
                if (t_done) t_valid <= 1'b0;
            end else if (ts == T_SEND) begin
                t_valid <= 1'b1;
                t_irq   <= 1'b0;
            end else if (due) begin
                t_valid <= 1'b1;
                t_irq   <= 1'b1;
                sent    <= lvl;
                due     <= 1'b0;
                rep     <= '0;
            end
        end
    always_comb begin
        th     = '0;
        th.src = SB_SRC_D2D;
        if (t_irq) begin
            th.op   = SB_MSG;
            th.be   = SB_VENDOR;
            th.dst  = SB_DST_CPL;
            th.addr = {15'd0, sent, SB_SUB_IRQ};
            t_data  = '0;
        end else begin
            th.op   = sc != SC_OK ? SB_CPL_64 : wr ? SB_CPL : wide ? SB_CPL_64 : SB_CPL_32;
            th.be   = h.be;
            th.tag  = h.tag;
            th.cr   = 1'b1;
            th.dst  = SB_DST_CPL;
            th.addr = 24'(sc);
            t_data  = sc != SC_OK ? 64'(h) : wr ? '0 : d;        // a request that failed goes back with its header
        end
        t_head = sb_seal(th, t_data);
    end
endmodule
`default_nettype wire
