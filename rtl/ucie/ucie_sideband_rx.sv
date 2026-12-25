// ucie_sideband_rx: receives sideband packets, checks both parities and hands them to the PHY
// or to the adapter.
//
// QUIET cycles without a bit are the silence between two groups of 64 bits; the next bit is the
// first of a group, whatever happened before. A packet with bad parity or an impossible header is
// dropped and counted. If the header was hit where it says "data follows", the next packet is lost too.
// So is a packet for an adapter that gives no credit back until the next packet comes.
`default_nettype none
module ucie_sideband_rx
    import ucie_phy_pkg::*;
#(
    parameter int CREDITS = 4
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               rx_data,              // a bit in every cycle with rx_en, in clk
    input  wire               rx_en,
    output logic              clock_seen,           // the clock pattern of SBINIT, twice in a row
    // PHY: a pulse, the fields stay for at least SB_GAP bit-times
    output logic              m_valid,
    output msg_t              m_msg,
    output logic [15:0]       m_info,
    output logic [SB_W-1:0]   m_data,
    // adapter
    output logic [31:0]       a_cfg,
    output logic              a_vld,
    input  wire               a_crd,
    output logic              o_err                 // a packet was dropped
);
    localparam int QUIET = 15;

    sb_hdr_t                        hdr;
    logic [SB_W-1:0]                sh;
    logic [$clog2(SB_W)-1:0]        n;
    logic [3:0]                     idle;
    logic                           full;           // sh holds a whole group
    logic                           data;           // it is the data of hdr
    logic                           hdr_ok, was_clock, is_clock;
    logic                           got, got_ok, to_phy;
    logic                           wait_c, busy;
    logic [1:0]                     w;
    logic [$clog2(CREDITS+1)-1:0]   crd;

    assign is_clock = sh == SB_CLOCK;
    assign to_phy   = hdr.dst[1:0] == SB_PHY[1:0];
    assign m_msg    = {hdr.code, hdr.sub};
    assign m_info   = hdr.info;
    assign m_data   = sh;

    always_ff @(posedge clk) begin
        if (rx_en)         sh  <= {rx_data, sh[SB_W-1:1]};
        if (full && !data) hdr <= sh;
        got_ok <= data ? hdr_ok && ^sh == hdr.dp : sb_header_ok(sh);
        case (w)
            2'd0:    a_cfg <= hdr[31:0];
            2'd1:    a_cfg <= hdr[63:32];
            2'd2:    a_cfg <= sh[31:0];
            default: a_cfg <= sh[63:32];
        endcase
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            n          <= '0;
            idle       <= '0;
            full       <= 1'b0;
            data       <= 1'b0;
            hdr_ok     <= 1'b0;
            was_clock  <= 1'b0;
            clock_seen <= 1'b0;
            got        <= 1'b0;
            m_valid    <= 1'b0;
            wait_c     <= 1'b0;
            busy       <= 1'b0;
            w          <= '0;
            a_vld      <= 1'b0;
            crd        <= ($clog2(CREDITS+1))'(CREDITS);
            o_err      <= 1'b0;
        end else begin
            if (rx_en) begin
                n    <= n + 1'b1;
                idle <= '0;
            end else if (32'(idle) == QUIET) n <= '0;
            else idle <= idle + 1'b1;
            full <= rx_en && 32'(n) == SB_W-1;

            // a group is complete
            clock_seen <= full && is_clock && was_clock;
            got        <= 1'b0;
            if (full) begin
                was_clock <= is_clock;
                hdr_ok    <= sb_header_ok(sh);
                data      <= !data && !is_clock && sb_has_data(sh[4:0]);
                got       <= data || !(is_clock || sb_has_data(sh[4:0]));
            end

            // a packet is complete
            m_valid <= got && got_ok && to_phy && hdr.op inside {OP_MSG, OP_MSG_D};
            o_err   <= (got && !got_ok) || (wait_c && rx_en);
            if (got && got_ok && !to_phy) wait_c <= 1'b1;
            else if (rx_en)               wait_c <= 1'b0;
            if (wait_c && crd != '0 && !rx_en) begin
                wait_c <= 1'b0;
                busy   <= 1'b1;
            end
            a_vld <= busy;
            if (busy) begin
                w <= w + 1'b1;
                if (w == (sb_has_data(hdr.op) ? 2'd3 : 2'd1)) begin
                    w    <= '0;
                    busy <= 1'b0;
                end
            end
            crd <= crd + ($clog2(CREDITS+1))'(a_crd) - ($clog2(CREDITS+1))'(wait_c && crd != '0 && !rx_en);
        end
endmodule
`default_nettype wire
