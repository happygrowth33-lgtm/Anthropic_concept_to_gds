// ucie_adapter_sb: the adapter's messages on the sideband.
//
// Packets go to the PHY and come from it 32 bits per cycle, low word first: 64 bits of header and,
// for some messages, 64 bits of data. The PHY has room for SB_CREDITS whole packets. The adapter
// takes every word as it comes and gives the credit back at the end of the packet.
//
// How long a packet is, its opcode says, and that is needed before the parity is known. A bit flips on the wire,
// where the PHY has nothing but the received opcode either to cut the stream into packets. So both sides of the RDI cut
// alike, damaged or not, and the credits fit. But a header that has lost the bit "data follow" turns its data into a packet of
// their own, which may read like a message. So nothing behind a header with wrong parity is believed until it is certain again
// where a packet begins.
// The open documents do not say what to do with a damaged packet (the adapter of UC Berkeley takes the link down): here it is
// dropped and counted, its credit goes back, and the sender repeats what gets no answer.
//
// Layout, parity and codes: ucie_adapter_pkg (from the UCIe generator of UC Berkeley).
`default_nettype none
module ucie_adapter_sb
    import ucie_adapter_pkg::*;
#(
    parameter logic NUM_IN_CRC = 1'b1           // announce that we understand numbered flits
) (
    input  wire         clk,
    input  wire         rst_n,
    // to send, one pulse each; a second pulse before the first has gone out is one message
    input  wire         put_cap,                // our capabilities
    input  wire         put_want,               // with put_cap: the partner's, or its vendor message, have not come yet
    input  wire         put_req,                // Req.Active
    input  wire         put_rsp,                // Rsp.Active
    input  wire         put_wait,               // Rsp.Active "not yet"
    input  wire         put_pmnak,              // no to L1 or L2
    input  wire         put_parnak,             // no to the link test with parity
    // received, one pulse each
    output logic        got_cap,
    output logic        cap_fits,               // with got_cap: the partner can do what we need
    output logic        got_own,                // the vendor message: the partner is of our kind
    output logic        own_num,                // with got_own: it understands numbered flits
    output logic        got_want,               // the partner still waits for our messages
    output logic        got_req,
    output logic        got_rsp,
    output logic        got_wait,
    output logic        got_pm,                 // Req.L1 or Req.L2
    output logic        got_parity,             // the partner wants to test the link with parity while it runs
    output logic        ev_bad,                 // packet dropped: parity error, or behind one
    // PHY
    output logic [31:0] r_lp_cfg,
    output logic        r_lp_cfg_vld,
    input  wire         r_pl_cfg_crd,           // the PHY has room for one more packet of ours
    input  wire  [31:0] r_pl_cfg,
    input  wire         r_pl_cfg_vld,
    output logic        r_lp_cfg_crd            // we have taken one packet of the PHY
);
    // ------------------------------------------------------------ send
    localparam int CRD_W = $clog2(SB_CREDITS + 1);
    typedef enum logic [2:0] {M_NUM, M_CAP, M_REQ, M_RSP, M_WAIT, M_PMNAK, M_PARNAK} msg_t;
    localparam int KINDS = 7;
    logic [KINDS-1:0] due, set;                 // messages waiting, by msg_t
    logic             want;
    msg_t             pick, cur;
    logic             any, busy, last;
    logic [1:0]       w;                        // word of the packet that goes out next
    logic [CRD_W-1:0] crd;
    logic [63:0]      head, data;

    // our own message goes before the capabilities, so that it is there when the link comes up
    assign set  = {put_parnak, put_pmnak, put_wait, put_rsp, put_req, put_cap, put_cap};
    assign any  = due != '0 && crd != '0;
    assign last = w == ((cur == M_CAP) ? 2'd3 : 2'd1);
    always_comb begin
        pick = M_WAIT;
        for (int i = KINDS - 1; i >= 0; i--) if (due[i]) pick = msg_t'(3'(i));
        data = '0;
        case (cur)
            M_NUM:   head = sb_header(SB_MSG, SB_VENDOR, SB_SUB_OURS,
                                      (16'(NUM_IN_CRC) << SB_BIT_NUMCRC) | (16'(want) << SB_BIT_WANT), '0);
            M_CAP:   begin
                         data = CAP_NEEDED;
                         head = sb_header(SB_MSG_DATA, SB_ADVCAP, SB_SUB_CAP, '0, CAP_NEEDED);
                     end
            M_REQ:   head = sb_header(SB_MSG, SB_REQ, SB_SUB_ACTIVE, '0, '0);
            M_RSP:   head = sb_header(SB_MSG, SB_RSP, SB_SUB_ACTIVE, '0, '0);
            M_PMNAK: head = sb_header(SB_MSG, SB_RSP, SB_SUB_PMNAK, '0, '0);
            M_PARNAK: head = sb_header(SB_MSG, SB_PARITY_RSP, SB_SUB_PARITY_NAK, '0, '0);
            default: head = sb_header(SB_MSG, SB_RSP, SB_SUB_ACTIVE, SB_INFO_STALL, '0);
        endcase
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            due <= '0; want <= 1'b0; busy <= 1'b0; cur <= M_NUM; w <= '0;
            crd <= CRD_W'(SB_CREDITS); r_lp_cfg_vld <= 1'b0;
        end else begin
            due <= due | set;
            crd <= crd + CRD_W'(r_pl_cfg_crd);
            if (put_cap) want <= put_want;
            if (busy) begin
                w <= w + 2'd1;
                if (last) busy <= 1'b0;
            end else if (any) begin
                busy <= 1'b1;
                cur  <= pick;
                w    <= '0;
                due  <= (due & ~(KINDS'(1) << pick)) | set;
                crd  <= crd - CRD_W'(1) + CRD_W'(r_pl_cfg_crd);
            end
            r_lp_cfg_vld <= busy;
        end
    always_ff @(posedge clk)
        if (busy) case (w)
            2'd0:    r_lp_cfg <= head[31:0];
            2'd1:    r_lp_cfg <= head[63:32];
            2'd2:    r_lp_cfg <= data[31:0];
            default: r_lp_cfg <= data[63:32];
        endcase

    // ------------------------------------------------------------ receive
    logic [1:0]  n;                             // word of the packet that comes next
    logic [63:0] h, d;
    logic        done, head_ok, ok, full;
    logic        doubt, sure;                   // the words may be cut in the wrong place; what comes next is a header
    assign full    = sb_has_data(h[4:0]);
    assign head_ok = (^h[62:0]) == 1'b0;
    // The last 64 bits, read as a header, are sound and bring no data: behind them begins a packet, whichever way we cut.
    assign sure    = full ? (^d[62:0]) == 1'b0 && !sb_has_data(d[4:0]) : head_ok;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            n <= '0; done <= 1'b0; doubt <= 1'b0;
        end else begin
            done <= 1'b0;
            if (done) doubt <= (doubt || !head_ok) && !sure;
            if (r_pl_cfg_vld) begin
                n <= n + 2'd1;
                if (n == (full ? 2'd3 : 2'd1) && n != 2'd0) begin
                    n    <= '0;
                    done <= 1'b1;
                end
            end
        end
    always_ff @(posedge clk)
        if (r_pl_cfg_vld) case (n)
            2'd0:    begin h[31:0] <= r_pl_cfg; d <= '0; end
            2'd1:    h[63:32] <= r_pl_cfg;
            2'd2:    d[31:0]  <= r_pl_cfg;
            default: d[63:32] <= r_pl_cfg;
        endcase

    logic       msg;                            // a sound message for an adapter
    logic [7:0] code, sub;
    assign ok   = head_ok && (^{h[63], d}) == 1'b0 && !doubt;
    assign msg  = done && ok && h[57:56] == SB_ID_D2D[1:0] && (h[4:0] == SB_MSG || h[4:0] == SB_MSG_DATA);
    assign code = h[21:14];
    assign sub  = h[39:32];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {got_cap, got_own, got_want, got_req, got_rsp, got_wait, got_pm, got_parity, ev_bad, r_lp_cfg_crd} <= '0;
        end else begin
            r_lp_cfg_crd <= done;
            ev_bad       <= done && !ok;
            got_cap      <= msg && code == SB_ADVCAP && sub == SB_SUB_CAP && full && h[55:40] != SB_INFO_STALL;
            got_own      <= msg && code == SB_VENDOR && sub == SB_SUB_OURS;
            got_want     <= msg && code == SB_VENDOR && sub == SB_SUB_OURS && h[40 + SB_BIT_WANT];
            got_req      <= msg && code == SB_REQ && sub == SB_SUB_ACTIVE;
            got_rsp      <= msg && code == SB_RSP && sub == SB_SUB_ACTIVE && h[55:40] != SB_INFO_STALL;
            got_wait     <= msg && (code == SB_RSP || code == SB_ADVCAP) && h[55:40] == SB_INFO_STALL;
            got_pm       <= msg && code == SB_REQ && (sub == SB_SUB_L1 || sub == SB_SUB_L2);
            got_parity   <= msg && code == SB_PARITY_REQ && sub == SB_SUB_PARITY;
        end
    always_ff @(posedge clk) begin
        cap_fits <= (d & CAP_NEEDED) == CAP_NEEDED;
        own_num  <= h[40 + SB_BIT_NUMCRC];
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic [1:0] ready;                          // two clock edges in reset: before that the registers hold anything
    initial ready = '0;
    always @(posedge clk) if (!rst_n) ready <= {ready[0], 1'b1};
    a_credit: assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) crd <= CRD_W'(SB_CREDITS));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
