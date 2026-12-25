// hbf_rst: resets of the whole base die, in the reference clock: pins RESETSB_n and RESETBD_n (7.3, 7.4) and the
// three kinds of BUCR (5.9.2.5) for every channel on its own.
//
// Four reset domains per channel, each with the clock of the RDI, each one contained in the one to its right:
//             adp  PHY main band, adapter   link  AXI over UCIe   ch  hbf_channel   sb  sideband of the PHY, hbf_sbreg
//   RESETSB_n  x                             x                     x                 x, and hbf_aon
//   RESETBD_n  x                             x                     x
//   BUCR 10    x                             x                     x
//   BUCR 01    x                             x                     only if the commands under way do not end (T_DRAIN)
//   BUCR 00    x
//
// A channel goes through a reset like this:
//   ANSWER  the host gets the answer to its write of BUCR
//   DRAIN   type 01 only: no new commands, wait until the channel has finished the old ones
//   CUT     *_on low: nobody listens any more to the parts that will be reset
//   RESET   their resets. When every part has told from its own clock that it is in reset, the main band of the PHY
//           follows: a PHY that stops its clock with it cannot make us miss a reset
//   FREE    resets end, *_on follows when they surely have; the PHY is let go last, so nothing arrives before
// 10 covers 01, 01 covers 00. A request that comes before the resets end is served together with the one under way: in
// ANSWER and DRAIN a stronger one takes over, with a full ANSWER of its own, and whatever this pass resets anyway is not
// reset once more afterwards, when the host is already back at work. What is left is carried out afterwards, as one of
// the strongest kind. RESETBD_n and RESETSB_n break in everywhere, and take the same way from CUT on.
//
// Power-up (7.4, figure 31): RESETBD_n is high from the beginning and says nothing. No channel starts before the
// host has written "voltages are ready" and RESETBD_n has been low since then (or was low at that time).
`default_nettype none
module hbf_rst #(
    parameter int NCH      = 16,
    parameter int FILTER   = 21,                        // cycles a pin has to stay: more than 100 ns at 200 MHz (tRSTF)
    parameter int T_ANSWER = 400,                       // 2 us at 200 MHz: packing, wire and some repeats of the link
    parameter int T_CUT    = 16,                        // until every receiver has seen *_on fall, or a reset end
    parameter int T_RESET  = 64,
    parameter int T_DRAIN  = 1_000_000                  // 5 ms at 200 MHz: more than one erase
) (
    input  wire                     clk,                // reference clock, 100 to 200 MHz
    input  wire                     por_n,              // low when the always-on supply comes up; released with clk
    input  wire                     resetsb_n,          // pins
    input  wire                     resetbd_n,
    input  wire                     volt_ok,            // hbf_aon

    output logic                    aon_rst_n,          // for this clock domain
    output logic                    sb_rst_n,           // for the sideband of the PHYs and, through hbf_sync_rst, for hbf_sbreg
    output logic                    bd_off,             // the whole die is held, or has never been started

    // channels
    input  wire  [NCH-1:0]          rq_valid,           // its rising edge is a request
    input  wire  [NCH-1:0][1:0]     rq_type,            // BUCR[1:0], looked at one cycle after the edge has been seen; 11 is no request
    input  wire  [NCH-1:0]          quiet,              // cut off from the link, and no command of it is under way
    input  wire  [NCH-1:0][2:0]     part_rst_n,         // {ch, link, adp}: the resets as the parts have them
    output logic [NCH-1:0]          adp_on,             // the part is connected
    output logic [NCH-1:0]          link_on,
    output logic [NCH-1:0]          ch_on,
    output logic [NCH-1:0]          phy_rst_n,          // all from flip-flops; each of the three below goes through an
    output logic [NCH-1:0]          adp_rst_n,          // hbf_sync_rst in the channel
    output logic [NCH-1:0]          link_rst_n,
    output logic [NCH-1:0]          ch_rst_n,
    output logic [NCH-1:0][2:0]     cause               // last reset: 0 power-up or RESETSB_n, 1 RESETBD_n, 4 / 5 / 6 BUCR 00 / 01 / 10,
                                                        // 7 BUCR 01 that had to take the channel along
);
    localparam int T_OFF = 2 * T_CUT + 4;               // until every channel is cut off and in reset

    // ------------------------------------------------------------ pins
    logic [1:0] pin, good;                              // {RESETSB_n, RESETBD_n}, synchronised and filtered
    hbf_sync #(.W(2)) u_pins (.clk, .rst_n(por_n), .d({resetsb_n, resetbd_n}), .q(pin));

    for (genvar i = 0; i < 2; i++) begin : filter
        logic [$clog2(FILTER)-1:0] n;                   // samples in a row that say something else
        always_ff @(posedge clk or negedge por_n)
            if (!por_n) begin
                n       <= '0;
                good[i] <= 1'b0;
            end else if (pin[i] == good[i]) n <= '0;
            else if (n == ($clog2(FILTER))'(FILTER - 1)) begin
                n       <= '0;
                good[i] <= pin[i];
            end else n <= n + 1'b1;
    end
    // RESETSB_n: first all channels go into reset in good order, then this clock domain and the sidebands follow. Once
    // begun it is carried out. The two resets have a flip-flop each because they lead to thousands of others.
    localparam int SB_W = $clog2(T_OFF > T_RESET ? T_OFF + 1 : T_RESET + 1);
    logic            sb_off;                            // RESETSB_n was low, the channels go off
    logic            sb_held;                           // and the two resets are there
    logic [SB_W-1:0] sb_left;
    always_ff @(posedge clk or negedge por_n)
        if (!por_n) begin
            sb_off <= 1'b1; sb_held <= 1'b1; sb_left <= SB_W'(T_RESET);
        end else if (!sb_off) begin
            sb_off  <= !good[1];
            sb_left <= SB_W'(T_OFF);
        end else if (sb_left != '0) sb_left <= sb_left - 1'b1;
        else if (!sb_held) begin
            sb_held <= 1'b1;
            sb_left <= SB_W'(T_RESET);
        end else if (good[1]) begin
            sb_held <= 1'b0;
            sb_off  <= 1'b0;
        end
    always_ff @(posedge clk or negedge por_n)
        if (!por_n) {aon_rst_n, sb_rst_n} <= '0;
        else        {aon_rst_n, sb_rst_n} <= {2{!sb_held}};

    logic seen;                                         // RESETBD_n was low since the voltages are ready
    always_ff @(posedge clk or negedge aon_rst_n)
        if (!aon_rst_n) begin
            seen   <= 1'b0;
            bd_off <= 1'b1;
        end else begin
            seen   <= volt_ok && (seen || !good[0]);
            bd_off <= !(volt_ok && seen && good[0]) || sb_off;
        end

    // ------------------------------------------------------------ one sequence per channel
    localparam int LONG  = T_DRAIN > T_ANSWER ? T_DRAIN : T_ANSWER;
    localparam int CNT_W = $clog2(LONG + T_RESET + T_CUT + 1);
    typedef enum logic [2:0] {S_RUN, S_ANSWER, S_DRAIN, S_CUT, S_RESET, S_FREE} state_t;
    typedef enum logic [2:0] {C_POWER = 3'd0, C_PIN = 3'd1, C_ADP = 3'd4, C_LINK = 3'd5, C_CH = 3'd6, C_MORE = 3'd7} cause_t;
    localparam logic [2:0] P_ADP = 3'b001, P_LINK = 3'b011, P_CH = 3'b111;      // {ch, link, adp}

    for (genvar c = 0; c < NCH; c++) begin : channel
        state_t           st;
        cause_t           why;
        logic [CNT_W-1:0] left;                         // cycles until the state is over
        logic [2:0]       part;                         // what this pass resets
        logic [2:0]       on, rst_n;
        logic             all;                          // this pass serves the pin
        logic [1:0]       req_q;
        logic             request, pend, take, over;    // take: this pass serves the request that waits
        logic [1:0]       kind, kind_nx;                // of the request that is carried out, and of the one that waits
        assign {ch_on[c], link_on[c], adp_on[c]}          = on;
        assign {ch_rst_n[c], link_rst_n[c], adp_rst_n[c]} = rst_n;
        assign over = left == '0;
        assign request = req_q == 2'b01 && rq_type[c] != 2'b11;
        always_comb case (st)
            S_RUN, S_ANSWER, S_DRAIN: take = pend;
            S_CUT, S_RESET:           take = pend && ({kind_nx[1], kind_nx != 2'b00, 1'b1} & ~part) == '0;
            default:                  take = 1'b0;      // the parts are alive again
        endcase

        always_ff @(posedge clk or negedge aon_rst_n)
            if (!aon_rst_n) begin
                st <= S_RESET; left <= CNT_W'(T_RESET); part <= P_CH; all <= 1'b1;
                on <= '0; rst_n <= '0; phy_rst_n[c] <= 1'b0;
                req_q <= '0; pend <= 1'b0; kind <= '0; kind_nx <= '0; why <= C_POWER; cause[c] <= C_POWER;
            end else begin
                req_q <= {req_q[0], rq_valid[c]};
                pend  <= request || (pend && !take);
                if (request) kind_nx <= pend && !take && kind_nx > rq_type[c] ? kind_nx : rq_type[c];
                if (!over) left <= left - 1'b1;

                if (bd_off && !(all && (st == S_CUT || st == S_RESET))) begin
                    st   <= S_CUT; left <= CNT_W'(T_CUT);
                    part <= P_CH;  on   <= '0;
                    all  <= 1'b1;  why  <= C_PIN;
                end else case (st)
                    S_RUN: if (pend) begin
                        st   <= S_ANSWER; left <= CNT_W'(T_ANSWER);
                        kind <= kind_nx;
                    end
                    S_ANSWER: if (take && kind_nx > kind) begin
                        left <= CNT_W'(T_ANSWER);
                        kind <= kind_nx;
                    end else if (over) begin
                        st <= S_CUT; left <= CNT_W'(T_CUT);
                        case (kind)
                            2'b00:   begin part <= P_ADP; on <= ~P_ADP; why <= C_ADP; end
                            2'b01:   begin st <= S_DRAIN; left <= CNT_W'(T_DRAIN); on <= 3'b101; end
                            default: begin part <= P_CH;  on <= ~P_CH;  why <= C_CH;  end
                        endcase
                    end
                    S_DRAIN: if (take && kind_nx == 2'b10) begin    // the commands need not end any more
                        st   <= S_ANSWER; left <= CNT_W'(T_ANSWER);
                        kind <= kind_nx;
                    end else if (quiet[c] || over) begin
                        st   <= S_CUT; left <= CNT_W'(T_CUT);
                        part <= quiet[c] ? P_LINK  : P_CH;
                        on   <= quiet[c] ? ~P_LINK : ~P_CH;
                        why  <= quiet[c] ? C_LINK  : C_MORE;
                    end
                    S_CUT: if (over) begin
                        st    <= S_RESET; left <= CNT_W'(T_RESET);
                        rst_n <= rst_n & ~part;
                    end
                    S_RESET: if ((part & part_rst_n[c]) != '0) left <= CNT_W'(T_RESET);
                    else begin                          // it is true now, so it may be told
                        cause[c]     <= why;
                        phy_rst_n[c] <= 1'b0;
                        if (over && !bd_off) begin
                            st    <= S_FREE; left <= CNT_W'(2 * T_CUT);
                            rst_n <= '1;
                        end
                    end
                    default: begin                      // S_FREE
                        if (left == CNT_W'(T_CUT)) on <= '1;
                        if (over) begin
                            st           <= S_RUN;
                            all          <= 1'b0;
                            phy_rst_n[c] <= 1'b1;
                        end
                    end
                endcase
                if (bd_off) pend <= 1'b0;
            end
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    // No part is reset before it has been cut off for T_CUT cycles, none is connected before its reset has ended for as long.
    logic began;
    initial began = 1'b0;
    always @(posedge clk) if (!aon_rst_n) began <= 1'b1;
    for (genvar c = 0; c < NCH; c++) begin : check
        logic [2:0] on, rn, on_q, rn_q;
        int         still [3];                          // cycles without a change of `on` or of the reset
        assign on = {ch_on[c], link_on[c], adp_on[c]};
        assign rn = {ch_rst_n[c], link_rst_n[c], adp_rst_n[c]};
        always_ff @(posedge clk) begin
            on_q <= on;
            rn_q <= rn;
            for (int p = 0; p < 3; p++) still[p] <= on[p] != on_q[p] || rn[p] != rn_q[p] ? 1 : still[p] + 1;
        end
        for (genvar p = 0; p < 3; p++) begin : part
            a_cut:  assert property (@(posedge clk) disable iff (!aon_rst_n || !began) rn_q[p] && !rn[p] |-> !on[p] && still[p] >= T_CUT - 1);
            a_free: assert property (@(posedge clk) disable iff (!aon_rst_n || !began) !on_q[p] && on[p] |-> rn[p] && still[p] >= T_CUT - 1);
        end
        a_order: assert property (@(posedge clk) disable iff (!aon_rst_n || !began) (rn[1] || !rn[0]) && (rn[2] || !rn[1]));
        a_phy:   assert property (@(posedge clk) disable iff (!aon_rst_n || !began)
            ($fell(phy_rst_n[c]) |-> !rn[0] && !$past(part_rst_n[c][0])) and ($rose(phy_rst_n[c]) |-> &rn && &on));
        // no reset is reported that has not happened
        a_told:  assert property (@(posedge clk) disable iff (!aon_rst_n || !began)
            $changed(cause[c]) |-> !$past(part_rst_n[c][0]) && (cause[c] == 3'(C_ADP) || !$past(part_rst_n[c][1])) &&
                                   (cause[c] == 3'(C_ADP) || cause[c] == 3'(C_LINK) || !$past(part_rst_n[c][2])));
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
