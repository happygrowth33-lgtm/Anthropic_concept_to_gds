// beat_pack, beat_unpack: words of W bits over a link of 7/8 W bits, 7 words in 8 beats (ring link and near link, soc.md section 6.2).
//
// A group starts with the flag `first` and goes on as long as words are waiting. Beat j carries the last j eighths of word j - 1 and the first 7 - j of
// word j, so beat 7 needs no new word. When no word waits, the rest of the last one goes out alone and the group ends: m words take m + 1 beats. The
// side bits of a word go with the beat that completes it.
`default_nettype none
module beat_pack #(
    parameter int W  = 2048,                    // a multiple of 8
    parameter int SB = 6,                       // side bits of a word, e.g. tag and last
    localparam int U = W / 8
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             i_valid,
    output wire             i_ready,
    input  wire  [W-1:0]    i_d,
    input  wire  [SB-1:0]   i_s,
    output logic            o_valid,            // registers
    input  wire             o_ready,
    output logic            o_first,
    output logic [7*U-1:0]  o_d,
    output logic [SB-1:0]   o_s
);
    logic [2:0]       j;                        // eighths of the last word that are still here
    logic [7*U-1:0]   rest;                     // its eighths 1 to 7
    logic [SB-1:0]    rest_s;
    wire              free = !o_valid | o_ready;
    wire              full = j == 3'd7;         // nothing of a new word fits
    wire              take = i_valid & i_ready;
    assign i_ready = free & !full;
    logic [7*U-1:0]   beat;
    always_comb begin                           // the last j eighths of the old word, then the first 7 - j of the new one
        beat = '0;
        for (int k = 0; k < 8; k++)
            for (int u = 0; u < 7; u++)
                if (j == 3'(k)) beat[u*U +: U] |= u < k ? rest[(7 - k + u) % 7 * U +: U] : i_d[(u - k + 8) % 8 * U +: U];
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            j       <= '0;
            o_valid <= 1'b0;
            o_first <= 1'b0;
        end else if (free) begin
            o_valid <= i_valid | (j != '0);
            o_first <= j == '0;
            j       <= take ? j + 1'b1 : '0;    // no word waits: the group ends with this beat
        end
    always_ff @(posedge clk) if (free) begin
        o_d <= beat;
        o_s <= rest_s;
    end
    always_ff @(posedge clk) if (take) begin
        rest   <= i_d[W-1:U];
        rest_s <= i_s;
    end
endmodule

// beat_unpack: the way back. No ready: whoever sends has counted the places behind it.
module beat_unpack #(
    parameter int W  = 2048,
    parameter int SB = 6,
    localparam int U = W / 8
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             i_valid,
    input  wire             i_first,
    input  wire  [7*U-1:0]  i_d,
    input  wire  [SB-1:0]   i_s,
    output logic            o_valid,            // registers
    output logic [W-1:0]    o_d,
    output logic [SB-1:0]   o_s
);
    logic [2:0]       j;                        // beat of the group that comes next
    logic [7*U-1:0]   part;                     // the first eighths of the word that is not complete yet
    logic [W-1:0]     word;
    logic [7*U-1:0]   next;
    wire  [2:0]       jj = i_first ? 3'd0 : j;
    always_comb begin
        word = '0;
        next = '0;
        for (int k = 0; k < 8; k++) if (jj == 3'(k)) begin
            for (int u = 0; u < 8; u++)
                if (k != 0) word[u*U +: U] |= u < 8 - k ? part[u % 7 * U +: U] : i_d[(u + k) % 8 % 7 * U +: U];
            for (int u = 0; u < 7 - k; u++) next[u*U +: U] |= i_d[(u + k) % 7 * U +: U];
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            j       <= '0;
            o_valid <= 1'b0;
        end else begin
            o_valid <= i_valid & !i_first;
            if (i_valid) j <= jj + 1'b1;
        end
    always_ff @(posedge clk) if (i_valid) begin
        part <= next;
        o_d  <= word;
        o_s  <= i_s;
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_group: assert property (@(posedge clk) disable iff (!rst_n) i_valid && !i_first |-> j != '0) else $error("beat_unpack: a group without its first beat");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
