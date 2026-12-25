// ucie_sideband_tx: sends the packets of the PHY and of the adapter over the serial sideband.
//
// 64 bits, then SB_GAP bit-times of silence, twice for a packet with data. A bit goes out in
// four of five cycles, 800 Mbit/s at 1 GHz; the front end moves the bits to its 800 MHz clock.
// Between packets the PHY goes first. It never has more than one request and one answer
// waiting, so the adapter gets through as well.
// A packet of the adapter is stored whole before it starts, since the parity of its data
// stands in its header; both parity bits are made here.
`default_nettype none
module ucie_sideband_tx
    import ucie_phy_pkg::*;
#(
    parameter int SLOT_LG = 2                       // packets of the adapter that find room
) (
    input  wire               clk,
    input  wire               rst_n,
    // SBINIT: the clock pattern instead of packets
    input  wire               clock,
    output logic              clock_sent,           // once per pattern
    // PHY: stable from q_valid until q_done
    input  wire               q_valid,
    input  wire msg_t         q_msg,
    input  wire [15:0]        q_info,
    input  wire               q_has,                // with data
    input  wire [SB_W-1:0]    q_data,
    output logic              q_done,
    // adapter
    input  wire [31:0]        a_cfg,
    input  wire               a_vld,
    output logic              a_crd,                // room for one more packet
    // wire
    output logic              tx_data,
    output logic              tx_en
);
    localparam int SLOTS = 1 << SLOT_LG;
    localparam int RATE  = 5;                       // one cycle in five has no bit
    localparam int LAST  = SB_W + SB_GAP - 1;

    // ---------------------------------------------------------------- packets of the adapter
    logic [31:0]        mem [SLOTS*4];
    logic [SLOTS-1:0]   m_has, m_dp;
    logic [SLOT_LG:0]   wr, rd;
    logic [1:0]         w;
    logic               w_has, w_last;
    assign w_has  = w == 2'd0 ? sb_has_data(a_cfg[4:0]) : m_has[wr[SLOT_LG-1:0]];
    assign w_last = w == (w_has ? 2'd3 : 2'd1);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wr <= '0;
            w  <= '0;
        end else if (a_vld) begin
            w <= w_last ? '0 : w + 1'b1;
            if (w_last) wr <= wr + 1'b1;
        end
    always_ff @(posedge clk)
        if (a_vld) begin
            mem[{wr[SLOT_LG-1:0], w}]  <= a_cfg;
            m_has[wr[SLOT_LG-1:0]]     <= w_has;
            m_dp[wr[SLOT_LG-1:0]]      <= w[1] && ((^a_cfg) ^ (w[0] && m_dp[wr[SLOT_LG-1:0]]));
        end

    // ---------------------------------------------------------------- sender
    typedef enum logic [1:0] {NONE, CLOCK, PHY, ADAPTER} src_t;
    src_t         src;
    sb_hdr_t      hdr;
    logic [2:0]   div;
    logic         tick, data, has, last, ending, cp, q_dp, b;
    logic [6:0]   pos;
    logic [31:0]  word;
    assign tick = 32'(div) != RATE-1;
    assign has  = src == PHY ? q_has : src == ADAPTER && m_has[rd[SLOT_LG-1:0]];
    assign last = has == data;                      // these are the last 64 bits of the packet ...

    always_comb begin
        hdr      = '0;
        hdr.op   = q_has ? OP_MSG_D : OP_MSG;
        hdr.src  = SB_PHY;
        hdr.dst  = SB_REMOTE | SB_PHY;
        {hdr.code, hdr.sub} = q_msg;
        hdr.info = q_info;
        case (src)
            PHY:     word = data ? q_data[32*pos[5] +: 32] : hdr[32*pos[5] +: 32];
            ADAPTER: word = mem[{rd[SLOT_LG-1:0], data, pos[5]}];
            default: word = SB_CLOCK[31:0];
        endcase
        b = word[pos[4:0]];
        if (src != CLOCK && !data && 32'(pos) == SB_W-2) b = cp;
        if (src != CLOCK && !data && 32'(pos) == SB_W-1) b = src == PHY ? q_dp : m_dp[rd[SLOT_LG-1:0]];
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            src        <= NONE;
            div        <= '0;
            data       <= 1'b0;
            ending     <= 1'b0;
            pos        <= '0;
            rd         <= '0;
            tx_en      <= 1'b0;
            clock_sent <= 1'b0;
            q_done     <= 1'b0;
            a_crd      <= 1'b0;
        end else begin
            div        <= tick ? div + 1'b1 : '0;
            tx_en      <= tick && src != NONE && 32'(pos) < SB_W;
            clock_sent <= 1'b0;
            q_done     <= 1'b0;
            a_crd      <= 1'b0;
            if (tick) begin
                pos <= pos + 1'b1;
                if (32'(pos) == SB_W-1) begin
                    ending     <= last;             // ... kept: q_has belongs to the next message from now on
                    clock_sent <= last && src == CLOCK;
                    q_done     <= last && src == PHY;
                    a_crd      <= last && src == ADAPTER;
                end
                if (32'(pos) == LAST) begin
                    pos  <= '0;
                    data <= 1'b1;
                end
                if (src == NONE || (32'(pos) == LAST && ending)) begin
                    if (src == ADAPTER) rd <= rd + 1'b1;
                    data <= 1'b0;
                    pos  <= '0;
                    src  <= clock ? CLOCK : q_valid ? PHY : wr != rd + (SLOT_LG+1)'(src == ADAPTER) ? ADAPTER : NONE;
                end
            end
        end
    always_ff @(posedge clk) begin
        q_dp    <= q_has && ^q_data;
        tx_data <= b && src != NONE;
        if (tick) cp <= b ^ (cp && pos != '0);
    end
endmodule
`default_nettype wire
