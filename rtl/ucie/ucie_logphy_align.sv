// ucie_logphy_align: what the receiver does for the training of the other die's transmitter.
//
//   go_clk    counts rx_clk against clk: is a clock there, and of the same frequency?
//   go_vld    tries the 32 bit positions of the valid lane until bursts and silence come out clean
//   go_lanes  moves every data lane by itself until its bursts descramble to zero, then watches
//             CHECKS more bursts; o_good says which lanes work
// A new job replaces the one that runs. Outside of jobs the module reports malformed words on
// the valid lane (o_mal), one pulse for all that come within a few cycles.
`default_nettype none
module ucie_logphy_align
    import ucie_phy_pkg::*;
#(
    parameter  int SKEW   = 8,
    parameter  int PASSES = 3,                      // times round all positions before a lane is given up
    parameter  int CHECKS = 8,                      // bursts watched at the end, one bad one is forgiven
    localparam int SH_W   = $clog2(UI + 2*SKEW)
) (
    input  wire              clk,
    input  wire              rst_n,
    // receiver
    input  wire              i_any,
    input  wire block_t      i_block,
    input  wire              i_gap,
    input  wire              i_mal,
    input  wire              i_tick,
    output logic             mal_clr,
    output logic [SH_W-1:0]  v_sh,
    output logic [LANES-1:0][SH_W-1:0] d_sh,
    // jobs
    input  wire              go_clk,
    input  wire              go_vld,
    input  wire              go_lanes,
    input  wire              vld_ok,                // what the front end says about the lanes in use
    input  wire lanes_t      lane_ok,
    output logic             done,
    output logic             ok,                    // of the first two jobs
    output lanes_t           o_good,                // of the third
    output logic             o_mal
);
    localparam int T_CLK  = 64;                     // rx_clk turns i_tick every eight cycles
    localparam int T_SET  = 16;                     // new position and clearing reach rx_clk, old words are gone
    localparam int T_LOOK = 56;                     // two bursts and more
    localparam int FIRST  = SKEW;                   // lowest position of the valid lane
    localparam int LAST   = SKEW + UI - 1;
    localparam int STEPS  = PASSES * (2*SKEW + 1);
    localparam int TRY_W  = STEPS < 2*UI ? $clog2(2*UI) : $clog2(STEPS + 1);

    typedef enum logic [2:0] {IDLE, CLOCK, V_SET, V_LOOK, D_FIND, D_ALL, D_CHECK} state_t;
    state_t                   state;
    logic [6:0]               n;                    // cycles, or bursts
    logic [$clog2(BURST+2)-1:0] words;              // since the last silence or since the start
    logic [TRY_W-1:0]         tries;
    logic [$clog2(BURST+1)-1:0] got;                // words in V_LOOK, whatever silence lies between
    logic                     tick_q, mal_q, moved, all;
    logic [SH_W-1:0]          lo_sh, hi_sh;         // range of the data lanes
    lanes_t                   nz, bad, lock, miss;
    logic                     burst;                // a whole burst has gone by

    assign burst = i_gap && 32'(words) == BURST;
    always_ff @(posedge clk) begin
        lo_sh  <= v_sh - SH_W'(SKEW);
        hi_sh  <= v_sh + SH_W'(SKEW);
        tick_q <= i_tick;
        mal_q  <= i_mal;
        for (int l = 0; l < LANES; l++) nz[l] <= i_any && i_block[l] != '0;
        bad    <= i_gap || state inside {IDLE, V_LOOK} ? '0 : bad | nz;
        all    <= &lock;
    end
    assign o_mal   = i_mal && !mal_q && state == IDLE;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            state   <= IDLE;
            n       <= '0;
            words   <= '0;
            tries   <= '0;
            moved   <= 1'b1;
            v_sh    <= SH_W'(FIRST);
            d_sh    <= '0;
            lock    <= '0;
            miss    <= '0;
            mal_clr <= 1'b0;
            done    <= 1'b0;
            ok      <= 1'b0;
            o_good  <= '0;
        end else begin
            done    <= 1'b0;
            mal_clr <= state == V_SET ? 32'(n) < T_SET/2 : state != V_LOOK && i_mal;
            n       <= n + 1'b1;
            if (i_gap)                             words <= '0;
            else if (i_any && 32'(words) <= BURST) words <= words + 1'b1;

            case (state)
                CLOCK: begin                        // tries counts the edges
                    if (i_tick != tick_q) tries <= tries + 1'b1;
                    if (32'(n) == T_CLK) begin
                        done  <= 1'b1;
                        ok    <= 32'(tries) inside {[T_CLK/8 - 1 : T_CLK/8 + 1]};
                        state <= IDLE;
                    end
                end
                V_SET: if (32'(n) == T_SET-1) begin
                    n     <= '0;
                    state <= V_LOOK;
                end
                V_LOOK: if (32'(n) == T_LOOK-1) begin
                    n     <= '0;
                    tries <= tries + 1'b1;
                    if (32'(got) == BURST && !i_mal) begin
                        done  <= 1'b1;
                        ok    <= vld_ok;
                        state <= IDLE;
                    end else begin
                        v_sh  <= 32'(v_sh) == LAST ? SH_W'(FIRST) : v_sh + 1'b1;
                        moved <= 1'b1;
                        state <= V_SET;
                        if (32'(tries) == 2*UI-1) begin     // all positions twice
                            done  <= 1'b1;
                            ok    <= 1'b0;
                            state <= IDLE;
                        end
                    end
                end
                D_FIND: if (burst) begin
                    tries <= tries + 1'b1;
                    for (int l = 0; l < LANES; l++)
                        if (!lock[l]) begin
                            if (!bad[l]) lock[l] <= 1'b1;
                            else         d_sh[l] <= d_sh[l] == hi_sh ? lo_sh : d_sh[l] + 1'b1;
                        end
                    state <= D_ALL;
                    n     <= '0;
                end
                D_ALL: if (n[1]) begin              // 'all' has settled
                    n     <= '0;
                    state <= all || 32'(tries) == STEPS ? D_CHECK : D_FIND;
                end
                D_CHECK: if (!burst) n <= n;
                else begin
                    miss <= miss | bad;
                    lock <= lock & ~(miss & bad);
                    if (32'(n) == CHECKS-1) begin
                        done   <= 1'b1;
                        o_good <= lock & ~(miss & bad) & lane_ok;
                        state  <= IDLE;
                    end
                end
                default: n <= '0;
            endcase

            if (go_clk || go_vld || go_lanes) begin
                n     <= '0;
                tries <= '0;
                lock  <= '0;
                miss  <= '0;
                words <= '1;                        // not a whole burst
                done  <= 1'b0;
                state <= go_clk ? CLOCK : go_vld ? V_SET : D_FIND;
                if (go_lanes) begin                 // where the lanes were unless valid has moved
                    moved <= 1'b0;
                    if (moved) d_sh <= {LANES{lo_sh}};
                end
            end
        end

    always_ff @(posedge clk)
        if (state != V_LOOK)                   got <= '0;
        else if (i_any && 32'(got) != BURST)   got <= got + 1'b1;
endmodule
`default_nettype wire
