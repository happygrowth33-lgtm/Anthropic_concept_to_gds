// attn_kvbuf: buffer for a few 4 KiB blocks that can be read along both axes.
//
// A block is 16 words of 256 bytes, one per token (or simply 4 KiB of weights). The key
// pass wants 64 neighbouring bytes of one token, the value pass 4 bytes of each of the
// 16 tokens. So the block is stored skewed: 4-byte unit u of quarter q of token t lies in
// RAM (q, (t + u) mod 16) at address t. Then both kinds of beat, and the arriving word,
// find their units in different RAMs, and a rotation puts them in order.
//
//            64 RAMs of 32 bits, address {slot, token}
//   words -> rotate by token -> [q=0][q=1][q=2][q=3] -> choose q -> rotate -> unpack -> row 0
//
// Order of the numbers in a beat: unit k of the beat, byte j, goes to multiplier 16*j + k.
// In a value pass k is the token, so each group of 16 multipliers forms one dimension's sum.
`default_nettype none
module attn_kvbuf import attn_pkg::*; #(
    parameter int SLOT_LG = 3,
    localparam int A_W    = SLOT_LG + 4
) (
    input  wire                             clk,
    input  wire                             rst_n,
    // arriving words: 16 per block, those of a block in order
    input  wire                             kd_v,
    input  wire  [SLOT_LG-1:0]              kd_slot,
    input  wire  [63:0][31:0]               kd_data,
    // the next beat: {token, quarter} of a key pass or of weights, or unit 0..47 of a value pass
    input  wire                             rd_v,
    input  wire                             rd_vp,
    input  wire  [SLOT_LG-1:0]              rd_slot,
    input  wire  [5:0]                      rd_beat,
    // RAMs [4*q .. 4*q+15], q = 0..3
    output logic                            m_we,
    output logic [A_W-1:0]                  m_waddr,
    output logic [3:0][NT-1:0][31:0]        m_wdata,
    output logic [3:0]                      m_re,
    output logic [NT-1:0][A_W-1:0]          m_raddr,
    input  wire  [3:0][NT-1:0][31:0]        m_rdata,
    // three cycles after rd_v
    output logic [NM-1:0][UN_W-1:0]         w
);
    // ------------------------------------------------------------------ write
    logic [(1 << SLOT_LG)-1:0][3:0] cnt;        // words so far; back at 0 after every block
    logic [SLOT_LG-1:0] slot_q;
    logic [3:0]         word_q;                 // the token
    logic [63:0][31:0]  data_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            m_we <= 1'b0;
            cnt  <= '0;
        end else begin
            m_we <= kd_v;
            if (kd_v) cnt[kd_slot] <= cnt[kd_slot] + 1'b1;
        end
    always_ff @(posedge clk)
        if (kd_v) begin
            slot_q <= kd_slot;
            word_q <= cnt[kd_slot];
            data_q <= kd_data;
        end
    assign m_waddr = {slot_q, word_q};
    always_comb
        for (int q = 0; q < 4; q++)
            for (int b = 0; b < NT; b++) m_wdata[q][b] = data_q[{2'(q), 4'(b) - word_q}];

    // ------------------------------------------------------------------- read
    logic [5:0] unit;                           // value pass: unit of the token's vector, 16..63
    logic [1:0] q0, q1, q2;
    logic [3:0] r0, r1, r2;                     // rotation
    assign unit = rd_beat + 6'd16;
    assign q0   = rd_vp ? unit[5:4] : rd_beat[1:0];
    assign r0   = rd_vp ? unit[3:0] : rd_beat[5:2];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) m_re <= '0;
        else        m_re <= rd_v ? 4'd1 << q0 : '0;
    always_ff @(posedge clk) begin
        if (rd_v) begin
            for (int b = 0; b < NT; b++) m_raddr[b] <= {rd_slot, rd_vp ? 4'(b) - r0 : r0};
            q1 <= q0;
            r1 <= r0;
        end
        q2 <= q1;
        r2 <= r1;
    end
    logic [NT-1:0][31:0] ch, ro;
    always_comb begin
        ch = m_rdata[q2];
        for (int k = 0; k < NT; k++) ro[k] = ch[4'(k) + r2];
    end
    always_ff @(posedge clk)
        for (int k = 0; k < NT; k++)
            for (int j = 0; j < NG; j++) w[j*NT + k] <= unpack(ro[k][j*8 +: 8]);
endmodule
`default_nettype wire
