// d2d_model: both die-to-die adapters and PHYs of one UCIe link, seen at the FDIs.
//
// Side 0 is the NPU, side 1 the base die. Each direction takes one 256-byte flit
// per cycle and hands it over cfg_lat cycles later (sampled at edge T, sampled by
// the other die at edge T + cfg_lat).
//
// Lost flits: the adapter of flit format 6 forwards a flit before its CRC has been
// checked and takes it back one cycle later with pl_flit_cancel. The model does
// the same: a broken flit arrives with wrong bits, is cancelled, everything behind
// it is dropped, a NAK travels back (cfg_lat), and the sender repeats from that flit
// on (cfg_lat again). While it repeats, pl_trdy is low.
//
// Bring-up as in UCIe: in-band presence, wake, state request, rx-active, Active. The two sides need not become Active together: side
// cfg_late does so cfg_skew cycles after the other one, or as soon as it has heard a flit, whatever comes first (ucie_adapter_lsm does the
// same). So the first flits of the early side stand at the FDI of the late one a few cycles before that is Active. With cfg_fill a side
// sends an empty flit in every cycle in which it has nothing else, as the open core does until it is ENABLED.
// do_retrain stops both senders (stall handshake) and trains the link again;
// do_linkerror breaks the link for good; pl_state_sts then shows cfg_lost.
`default_nettype none
module d2d_model #(
    parameter int RETRY_LG = 9                  // flits a sender keeps until they are acknowledged
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [7:0]          cfg_lat,        // 1..255
    input  wire  [31:0]         cfg_err,        // share of flits that arrive broken, in 1/2**32
    input  wire  [9:0]          cfg_trdy_pm,    // cycles per 1000 with pl_trdy low
    input  wire  [7:0]          cfg_skew,       // one side comes up this many cycles after the other,
    input  wire                 cfg_late,       // this one
    input  wire                 cfg_fill,       // empty flits in all idle cycles
    input  wire                 do_retrain,
    input  wire                 do_linkerror,
    input  wire  [3:0]          cfg_lost,       // LinkError, LinkReset, Disabled or Reset

    input  wire  [1:0]          lp_valid,
    input  wire  [1:0]          lp_irdy,
    input  wire  [1:0][2047:0]  lp_data,
    input  wire  [1:0]          lp_stallack,
    input  wire  [1:0][3:0]     lp_state_req,
    input  wire  [1:0]          lp_wake_req,
    input  wire  [1:0]          lp_clk_ack,
    input  wire  [1:0]          lp_rx_active_sts,
    input  wire  [1:0]          lp_linkerror,
    output logic [1:0]          pl_valid,
    output logic [1:0][2047:0]  pl_data,
    output logic [1:0]          pl_flit_cancel,
    output logic [1:0]          pl_trdy,
    output logic [1:0]          pl_stallreq,
    output logic [1:0][3:0]     pl_state_sts,
    output logic [1:0]          pl_inband_pres,
    output logic [1:0]          pl_clk_req,
    output logic [1:0]          pl_wake_ack,
    output logic [1:0]          pl_rx_active_req,

    output logic [31:0]         n_flits [2],    // accepted, by sending side
    output logic [31:0]         n_replays [2],
    output logic                active
);
    localparam int DEPTH = 1 << RETRY_LG;
    localparam logic [3:0] ST_RESET = 4'h0, ST_ACTIVE = 4'h1, ST_LINKERROR = 4'hA, ST_RETRAIN = 4'hB;
    localparam int TRAIN = 32;                  // cycles spent training, only there to be passed through

    // ---------------------------------------------------------------- one direction
    logic [2047:0] mem [2][DEPTH];
    int            wr [2], snd [2], acked [2];  // next to accept, next to send, oldest kept
    int            exp_seq [2];                 // receiver: next good flit
    logic          drop [2];                    // receiver: waits for the repeat
    int            now;
    typedef struct {int t; int seq; logic bad;} flit_t;
    typedef struct {int t; int seq; logic nak;} ack_t;
    flit_t         air [2][$];
    ack_t          back [2][$];
    logic [1:0]    run;                         // side s may start flits
    logic          run_d;
    logic [1:0]    cancel;                      // the flit handed over now is broken
    typedef enum logic [2:0] {P_RESET, P_WAKE, P_RX, P_ACTIVE, P_STALL, P_TRAIN, P_ERROR} phase_t;
    phase_t        state;

    function automatic logic [2047:0] damage(input logic [2047:0] d);
        damage = d;                             // a burst of flipped bits
        for (int i = 0; i < 8; i++) damage[$urandom_range(2047)] ^= 1'b1;
        damage[$urandom_range(63) * 32 +: 32] ^= $urandom();
    endfunction

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            now <= 0;
            for (int d = 0; d < 2; d++) begin
                wr[d] = 0; snd[d] = 0; acked[d] = 0; exp_seq[d] = 0; drop[d] = 0;
                air[d].delete(); back[d].delete();
                n_flits[d] <= 0; n_replays[d] <= 0;
            end
            pl_valid <= '0; pl_flit_cancel <= '0; pl_trdy <= '0; run_d <= 1'b0; cancel <= '0;
        end else begin
            now   <= now + 1;
            run_d <= |run;
            for (int d = 0; d < 2; d++) begin   // from side d to side 1-d
                automatic int lat = int'(cfg_lat);
                pl_valid[1-d]       <= 1'b0;
                pl_flit_cancel[1-d] <= 1'b0;
                // acknowledgements reach the sender
                while (back[d].size() != 0 && back[d][0].t <= now) begin
                    automatic ack_t a = back[d].pop_front();
                    acked[d] = a.seq;
                    if (a.nak) begin
                        snd[d] = a.seq;         // go back
                        n_replays[d] <= n_replays[d] + 1;
                    end
                end
                if (lp_valid[d] && lp_irdy[d] && pl_trdy[d]) begin
                    mem[d][wr[d] % DEPTH] = lp_data[d];
                    wr[d]++;
                    n_flits[d] <= n_flits[d] + 1;
                end else if (cfg_fill && pl_trdy[d]) begin
                    mem[d][wr[d] % DEPTH] = {{63{$urandom()}}, 32'd1};      // bits 7:6: empty; the rest may be anything, the 1 is for the log
                    wr[d]++;
                end
                if (snd[d] != wr[d]) begin
                    automatic logic bad = (cfg_err != 0) && ($urandom() < cfg_err);
                    air[d].push_back('{now + lat - 1, snd[d], bad});
                    snd[d]++;
                end
                // the other die
                if (air[d].size() != 0 && air[d][0].t <= now) begin
                    automatic flit_t f = air[d].pop_front();
                    if (drop[d] && f.seq == exp_seq[d]) drop[d] = 0;    // the repeat begins
                    if (!drop[d]) begin
                        pl_valid[1-d] <= 1'b1;
                        pl_data[1-d]  <= f.bad ? damage(mem[d][f.seq % DEPTH]) : mem[d][f.seq % DEPTH];
                        if (f.bad) drop[d] = 1; else exp_seq[d]++;
                        back[d].push_back('{now + lat, exp_seq[d], f.bad});
                        cancel[1-d] <= f.bad;
                    end
                end
                if (cancel[1-d]) begin
                    pl_flit_cancel[1-d] <= 1'b1;
                    cancel[1-d]         <= 1'b0;
                end
                // nothing new while flits are repeated or the buffer is nearly full
                pl_trdy[d] <= run[d] && snd[d] == wr[d] && (wr[d] - acked[d] < DEPTH - 4)
                              && ($urandom_range(999) >= 32'(cfg_trdy_pm));
            end
            if (state == P_ERROR) begin
                pl_valid <= '0; pl_flit_cancel <= '0; pl_trdy <= '0;
                for (int d = 0; d < 2; d++) begin air[d].delete(); back[d].delete(); end
            end
        end

    // ------------------------------------------------------- bring-up, both sides
    int         cnt;
    logic       drained;
    logic [1:0] up, heard;                      // side s reports Active, has got a flit since the last training
    assign run     = up & {2{state == P_ACTIVE && !do_retrain && !do_linkerror}};
    assign active  = state == P_ACTIVE && (&up);
    assign drained = wr[0] == exp_seq[0] && wr[1] == exp_seq[1] && !run_d;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            state <= P_RESET; cnt <= 0; up <= '0; heard <= '0;
            pl_inband_pres <= '0; pl_clk_req <= '0; pl_wake_ack <= '0; pl_rx_active_req <= '0; pl_stallreq <= '0;
            pl_state_sts <= {2{ST_RESET}};
        end else begin
            cnt         <= cnt + 1;
            pl_wake_ack <= lp_wake_req;
            heard       <= state == P_ACTIVE ? heard | pl_valid : '0;
            case (state)
                P_RESET: if (cnt == TRAIN) begin
                    pl_inband_pres <= '1;
                    pl_clk_req     <= '1;
                    state          <= P_WAKE;
                end
                P_WAKE: if (&pl_wake_ack && &lp_clk_ack && lp_state_req == {2{ST_ACTIVE}}) begin
                    pl_rx_active_req <= '1;
                    state            <= P_RX;
                end
                P_RX: if (&lp_rx_active_sts) begin
                    state <= P_ACTIVE;
                    cnt   <= 0;
                end
                P_ACTIVE: begin
                    for (int s = 0; s < 2; s++) begin
                        if (s != int'(cfg_late) || cnt >= int'(cfg_skew) || heard[s]) up[s] <= 1'b1;
                        if (up[s]) pl_state_sts[s] <= ST_ACTIVE;
                    end
                    if (do_retrain) begin
                        pl_stallreq <= '1;
                        state       <= P_STALL;
                    end
                end
                P_STALL: if (&lp_stallack && drained) begin
                    pl_state_sts     <= {2{ST_RETRAIN}};
                    pl_rx_active_req <= '0;
                    state            <= P_TRAIN;
                    up               <= '0;
                    cnt              <= 0;
                end
                P_TRAIN: begin
                    if (cnt == 2) pl_stallreq <= '0;
                    if (cnt >= TRAIN && lp_stallack == '0 && lp_rx_active_sts == '0 && lp_state_req == {2{ST_ACTIVE}}) begin
                        pl_rx_active_req <= '1;
                        state            <= P_RX;
                    end
                end
                default: ;
            endcase
            if (do_linkerror || lp_linkerror != '0) begin
                state        <= P_ERROR;
                if (state != P_ERROR) pl_state_sts <= {2{do_linkerror ? cfg_lost : ST_LINKERROR}};
                pl_stallreq  <= '0;
                up           <= '0;
            end
        end

    // ------------------------------------------------- rules of the FDI, both dies
    for (genvar s = 0; s < 2; s++) begin : rule
        a_valid_irdy: assert property (@(posedge clk) disable iff (!rst_n) lp_valid[s] |-> lp_irdy[s]);
        a_only_active: assert property (@(posedge clk) disable iff (!rst_n)
            lp_valid[s] && state != P_ERROR |-> pl_state_sts[s] == ST_ACTIVE);
        a_hold: assert property (@(posedge clk) disable iff (!rst_n)
            lp_valid[s] && !pl_trdy[s] && !pl_stallreq[s] && state == P_ACTIVE |=> lp_valid[s] && $stable(lp_data[s]));
        a_quiet_in_stall: assert property (@(posedge clk) disable iff (!rst_n) lp_stallack[s] |-> !lp_valid[s]);
        a_ack_asked: assert property (@(posedge clk) disable iff (!rst_n) $rose(lp_stallack[s]) |-> $past(pl_stallreq[s]));
    end
endmodule
`default_nettype wire
