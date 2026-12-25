// lane_model: what lies between two logical PHYs of a UCIe-A x64 module, one direction. A model of
// serialiser, wires, deserialiser and forwarded clock, not a design.
//
// The main band is a stream of bits per lane. The receiving side cuts it into words of 32 with
// rx_clk_i, which the bench makes: average frequency of tx_clk, any phase, slow wander. Every lane is
// late by DLY words, by offset (the same for all) and by its own skew. rx_clk_o runs while the
// transmitter is on.
// Errors: at random places, `mean` bits apart on average over all lanes (0: none); all bits of flip_ui on
// the lanes of flip while these are set; lanes that stand still. The sideband has its own random errors.
// Order of the lanes in all vectors: 63..0 data, 67..64 spare, 68 valid.
//
// afe_model, below, answers the calibration requests of one PHY.
`default_nettype none
module lane_model #(
    parameter int DLY = 3                           // cycles from tx_data to rx_data, up to one more by phase
) (
    input  wire               rst_n,
    // transmitting die
    input  wire               tx_clk,
    input  wire [63:0][31:0]  tx_data,
    input  wire [31:0]        tx_vld,
    input  wire [3:0][31:0]   tx_red,
    input  wire               tx_en,
    input  wire               sb_tx_data,
    input  wire               sb_tx_clk_en,
    // receiving die
    input  wire               rx_clk_i,
    output wire               rx_clk_o,
    output logic [63:0][31:0] rx_data,
    output logic [31:0]       rx_vld,
    output logic [3:0][31:0]  rx_red,
    input  wire               clk,                  // of the receiving die, for its sideband
    output logic              sb_rx_data,
    output logic              sb_rx_clk_en,
    // conditions; may change at any time
    input  wire [4:0]         offset,
    input  wire [68:0][4:0]   skew,
    input  wire [68:0]        dead,
    input  wire [68:0]        dead_val,
    input  wire [31:0]        mean,
    input  wire [68:0]        flip,
    input  wire [31:0]        flip_ui,
    input  wire [31:0]        sb_mean,
    input  wire               sb_flip               // its rising edge turns the next bit of the sideband
);
    localparam int N    = 69;
    localparam int RING = 16;

    // ---------------------------------------------------------------- main band
    logic [N-1:0][31:0] ring [RING];
    logic               en, running;
    bit                 seen;                       // nothing holds before the first reset
    always_ff @(negedge rst_n) seen <= 1'b1;
    int                 wr, rd;                     // words sent, words cut out of the stream
    always_ff @(posedge tx_clk or negedge rst_n)
        if (!rst_n) wr <= 0;
        else begin
            ring[wr % RING] <= {tx_vld & {32{tx_en}}, tx_red & {128{tx_en}}, tx_data & {2048{tx_en}}};
            wr              <= wr + 1;
        end

    // the clock starts and stops while it is low
    always_ff @(negedge rx_clk_i or negedge rst_n)
        if (!rst_n) en <= 1'b0;
        else        en <= tx_en;
    assign rx_clk_o = rx_clk_i & en;

    int          left;                              // bits until the next error
    function automatic int gap(input int m);
        gap = 1 + int'($floor(-$ln((real'($urandom_range(999_999_999)) + 1.0) / 1.0e9) * real'(m)));
    endfunction

    always_ff @(posedge rx_clk_i or negedge rst_n)
        if (!rst_n) begin
            rd      <= 0;
            running <= 1'b0;
            left    <= 0;
            {rx_vld, rx_red, rx_data} <= '0;
        end else begin
            logic [N-1:0][31:0] w;
            running <= 1'b1;
            rd      <= running ? rd + 1 : wr - DLY;
            a_near: assert (!seen || !running || (wr - rd >= 1 && wr - rd < RING - 2))
                else $error("rx_clk is %0d words behind tx_clk, the model holds 1 to %0d", wr - rd, RING - 3);
            for (int l = 0; l < N; l++) begin
                int d;
                d    = 32'(offset) + 32'(skew[l]);
                w[l] = 32'({ring[(rd + RING - d/32) % RING][l], ring[(rd + 2*RING - d/32 - 1) % RING][l]} >> (32 - d % 32));
                if (flip[l]) w[l] ^= flip_ui;
                if (dead[l]) w[l] = {32{dead_val[l]}};
            end
            if (mean != 0) begin
                int k;
                k = left;
                while (k < 32*N) begin
                    w[k / 32][k % 32] ^= 1'b1;
                    k += gap(int'(mean));
                end
                left <= k - 32*N;
            end else left <= 0;
            {rx_vld, rx_red, rx_data} <= w;
        end

    // ---------------------------------------------------------------- sideband: bits keep their distance
    logic        sb_ring [64];
    int          sb_wr, sb_rd, sb_left;
    logic        flip_q, hit;
    always_ff @(posedge tx_clk or negedge rst_n)
        if (!rst_n) sb_wr <= 0;
        else if (sb_tx_clk_en) begin
            sb_ring[sb_wr % 64] <= sb_tx_data;
            sb_wr               <= sb_wr + 1;
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            sb_rd        <= 0;
            sb_left      <= 0;
            sb_rx_clk_en <= 1'b0;
            sb_rx_data   <= 1'b0;
            flip_q       <= 1'b0;
            hit          <= 1'b0;
        end else begin
            sb_rx_clk_en <= sb_rd != sb_wr;
            flip_q       <= sb_flip;
            if (sb_flip && !flip_q)  hit <= 1'b1;
            else if (sb_rd != sb_wr) hit <= 1'b0;
            if (sb_rd != sb_wr) begin
                sb_rd      <= sb_rd + 1;
                sb_rx_data <= sb_ring[sb_rd % 64] ^ hit ^ (sb_mean != 0 && sb_left == 0);
                sb_left    <= sb_mean == 0 ? 0 : sb_left == 0 ? gap(int'(sb_mean)) : sb_left - 1;
            end
        end
endmodule

// afe_model: answers every calibration request after `cycles`, with the result `good` per receiver.
// `fast` tells the wires that the rate has changed, which may move offset and skew.
module afe_model (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         afe_req,
    input  wire [1:0]   afe_step,
    output logic        afe_ack,
    output logic [68:0] afe_ok,                     // [0] valid, [4:1] spare lanes, [68:5] data lanes
    input  wire [15:0]  cycles,
    input  wire [68:0]  good,                       // same order
    output logic        fast
);
    logic [15:0] n;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            n       <= '0;
            afe_ack <= 1'b0;
            fast    <= 1'b0;
            afe_ok  <= '0;
        end else if (!afe_req) begin
            n       <= '0;
            afe_ack <= 1'b0;
        end else if (n < cycles) n <= n + 1'b1;
        else begin
            afe_ack <= 1'b1;
            afe_ok  <= good;
            fast    <= afe_step != 2'd0;
        end
endmodule
`default_nettype wire
