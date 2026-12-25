// ucie_adapter_tx: sending side of the adapter with the control of the retry buffer.
//
// A payload flit gets its number and its place in the buffer when it is accepted. In the next
// cycle header and CRC are added and it is on the RDI one cycle later: accepted at edge T, sampled
// by the PHY at edge T+2. With nothing to send, but something to tell the partner, a NOP flit goes out.
//
// A repeat reads the buffer from the first unacknowledged flit and enters the same path; new flits
// wait that long. The CRC of the payload is calculated once and kept with the flit; header and
// number change from one try to the next and are added to it, which the CRC allows because it is
// linear. So a bit that flips in the buffer does not get a fresh and fitting CRC: the receiver finds it.
//
// Whenever tx_en falls everything between the buffer and the PHY is dropped, and when it rises
// again all unacknowledged flits are repeated. Nothing here waits for the PHY to take a flit.
`default_nettype none
module ucie_adapter_tx
    import ucie_adapter_pkg::*;
#(
    parameter int RETRY_LG     = 6,             // 2**RETRY_LG flits in the retry buffer (at most 127 are used)
    parameter int REPLAY_TMO   = 375,           // cycles without progress before a repeat starts by itself
    parameter int REPLAY_TRIES = 4              // such repeats in vain before the link is trained again
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // protocol layer
    input  wire                 lp_valid,
    input  wire                 lp_irdy,
    input  wire  [FLIT_W-1:0]   lp_data,
    output logic                pl_trdy,
    // PHY
    output logic                r_lp_valid,
    output logic [FLIT_W-1:0]   r_lp_data,
    input  wire                 r_pl_trdy,
    // link state
    input  wire                 tx_en,          // the partner listens and the PHY takes flits
    input  wire                 fdi_open,       // our protocol layer may send
    input  wire                 num_in_crc,     // the partner understands numbered flits
    output logic                quiet,          // no flit on the RDI and none ready for it
    output logic                give_up,        // the repeats do not help
    output logic                progress,       // pulse: something was acknowledged
    // what the receiver wants to tell the partner
    input  wire  [7:0]          rx_last,        // number of the last good flit
    input  wire                 rx_nak,         // ask for everything behind it again
    input  wire                 rx_due,         // an acknowledgement is due
    output logic                ack_sent,       // rx_last has gone out in this cycle
    // what the partner has told us
    input  wire                 ack_v,
    input  wire                 ack_nak,
    input  wire  [7:0]          ack_num,
    // retry buffer
    output logic                ram_we,
    output logic [RETRY_LG-1:0] ram_waddr,
    output logic [KEEP_W-1:0]   ram_wdata,
    output logic                ram_re,
    output logic [RETRY_LG-1:0] ram_raddr,
    input  wire  [KEEP_W-1:0]   ram_rdata,      // one cycle after ram_re, stays until the next
    // for the counters, one pulse per event
    output logic                ev_new,         // payload flit accepted
    output logic                ev_out,         // payload flit sent, new or repeated
    output logic                ev_again,       // payload flit sent again
    output logic                ev_nop,
    output logic                ev_replay       // a repeat begins
);
    localparam int SLOTS  = (1 << RETRY_LG) > MAX_UNACKED ? MAX_UNACKED : 1 << RETRY_LG;
    localparam int CNT_W  = 8;
    localparam int TMO_W  = $clog2(REPLAY_TMO + 1);
    // Time and not the number of repeats decides when to give up: several Naks in a row may restart
    // a repeat before its first flit can have been acknowledged.
    localparam int PATIENCE = (REPLAY_TRIES + 1) * REPLAY_TMO;
    localparam int PAT_W    = $clog2(PATIENCE + 1);

    logic run, run_q;                           // sending, from the second cycle of tx_en on
    assign run = tx_en && run_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) run_q <= 1'b0;
        else        run_q <= tx_en;

    // ------------------------------------------------------------ flits on the way
    logic [7:0]          nxt, newest;           // number of the next new flit and of the one before it
    logic [7:0]          ackd;                  // last acknowledged number
    logic [CNT_W-1:0]    cnt, cnt_a;            // flits kept; the same after this cycle's acknowledgement
    logic [CNT_W-1:0]    rest;                  // flits newer than ack_num
    logic [RETRY_LG-1:0] wr_ptr;                // where the next goes; the oldest is cnt places before
    logic                take, hit;

    assign take     = lp_valid && lp_irdy && pl_trdy;
    assign rest     = seq_dist(newest, ack_num);
    assign hit      = ack_v && rest <= cnt;     // anything else is old, or never was sent
    assign cnt_a    = hit ? rest : cnt;
    assign progress = hit && rest != cnt;
    assign ev_new   = take;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            nxt <= SEQ_FIRST; newest <= SEQ_LAST; ackd <= SEQ_LAST; cnt <= '0; wr_ptr <= '0;
        end else begin
            // both counts are ready before it is known whether the acknowledgement is valid
            cnt <= hit ? (take ? rest + 1'b1 : rest) : (take ? cnt + 1'b1 : cnt);
            if (take) begin
                nxt    <= seq_next(nxt);
                newest <= nxt;
                wr_ptr <= wr_ptr + 1'b1;
            end
            if (hit) ackd <= ack_num;
        end

    // ------------------------------------------------------------ when to repeat
    logic                want;                  // a repeat is due
    logic                start;                 // it begins
    logic [CNT_W-1:0]    left, left_n;          // flits still to be read
    logic                rd_v, rd_v_n;          // the buffer's output holds a flit
    logic                rd_take;               // it moves on
    logic [RETRY_LG-1:0] rd_ptr;
    logic [7:0]          rd_num;                // number of the flit at the buffer's output
    logic [TMO_W-1:0]    tmo;
    logic [PAT_W-1:0]    since;                 // cycles since something was acknowledged
    logic                busy, late, spent, want_n;
    logic                go;                    // the flit in the header stage moves on
    logic                s_new;                 // the flit in the header stage is being written to the buffer

    assign busy   = want || left != '0 || rd_v;
    assign late   = tmo == TMO_W'(REPLAY_TMO) && !want;     // void in the cycle in which a Nak starts a repeat anyway
    assign spent  = since == PAT_W'(PATIENCE);
    // It begins one cycle after its reason. No flit comes in then, because want_n holds pl_trdy down;
    // one accepted just before is repeated with the others. A new reason during a repeat starts it anew.
    assign start  = want && run;
    assign want_n = !run ? tx_en && cnt_a != '0 : (hit && ack_nak && cnt_a != '0) || late;

    assign rd_take = rd_v && go;
    assign ram_re  = left != '0 && (go || !rd_v);
    assign left_n  = !run ? '0 : start ? cnt : left - CNT_W'(ram_re);
    assign rd_v_n  = run && !start && (ram_re || (rd_v && !rd_take));
    assign ram_raddr = rd_ptr;
    assign ev_replay = start && cnt != '0;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            want <= 1'b0; left <= '0; rd_v <= 1'b0; tmo <= '0; since <= '0; give_up <= 1'b0;
        end else begin
            want    <= want_n;
            left    <= left_n;
            rd_v    <= rd_v_n;
            // the clock runs while flits wait for their acknowledgement and nothing else is going on
            tmo     <= (!run || busy || progress || late || cnt == '0) ? '0 : tmo + 1'b1;
            since   <= (!run || progress || cnt == '0) ? '0 : spent ? since : since + 1'b1;
            give_up <= run && spent;
        end
    always_ff @(posedge clk)
        if (start) begin
            rd_ptr <= wr_ptr - RETRY_LG'(cnt);
            rd_num <= seq_next(ackd);
        end else begin
            if (ram_re)  rd_ptr <= rd_ptr + 1'b1;
            if (rd_take) rd_num <= seq_next(rd_num);
        end

    // ------------------------------------------------------------ header stage
    logic                s_v, s_rep, s_expl;    // valid, from the buffer, must name its number
    logic [7:0]          s_num, sent_num;       // number; that of the last payload flit that went on
    logic [RETRY_LG-1:0] s_addr;
    logic [PAY_W-1:0]    s_d;
    logic [2*CRC_W-1:0]  s_crc;                 // as kept in the buffer
    logic                fresh;                 // no payload flit yet since the start or repeat
    logic                alt;                   // the last payload flit carried an acknowledgement
    logic                nop, send, tell;
    logic [HDR_W-1:0]    hdr;
    logic [CRC_W-1:0]    t0, t1, own;           // CRC of the payload halves, share of the number
    logic [2*CRC_W-1:0]  base;
    logic [FLIT_W-1:0]   f_d;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            s_v <= 1'b0; s_new <= 1'b0; s_rep <= 1'b0; s_expl <= 1'b0; fresh <= 1'b1;
        end else begin
            s_new <= take;
            s_v   <= take || (run && (rd_take || (s_v && !go)));
            if (take || rd_take) begin
                s_rep  <= !take;
                s_expl <= fresh;
            end
            if (!run || start)        fresh <= 1'b1;
            else if (take || rd_take) fresh <= 1'b0;
        end
    // The 2,048 registers load with pl_trdy, not with take: lp_valid and lp_irdy come late, because the block below us makes them from our
    // pl_state_sts in the same cycle. pl_trdy means that this stage is free (a_free); without take nobody looks at what was caught.
    always_ff @(posedge clk)
        if (pl_trdy || rd_take) begin
            s_d    <= pl_trdy ? flit_payload(lp_data) : ram_rdata[PAY_W-1:0];
            s_crc  <= ram_rdata[PAY_W +: 2*CRC_W];
            s_num  <= pl_trdy ? nxt : rd_num;
            s_addr <= wr_ptr;
        end

    assign t0        = crc_body({s_d[PAY0_W-1:0], HDR_W'(0)});
    assign t1        = crc_body(s_d[PAY0_W +: BODY_W]);
    assign ram_we    = s_new;
    assign ram_waddr = s_addr;
    assign ram_wdata = {t1, t0, s_d};

    // Every second payload flit names its own number, the first after a start or repeat always.
    assign nop      = run && !s_v && (rx_nak || rx_due);
    assign send     = go && run && (s_v || nop);
    assign tell     = nop || (!s_expl && !alt);
    assign ack_sent = send && tell;
    assign hdr      = hdr_build(s_v ? PID_DATA : PID_NOP, !tell ? K_EXPL : rx_nak ? K_NAK : K_ACK, tell ? rx_last : s_num);
    assign own      = num_in_crc ? crc_num(s_v ? s_num : sent_num) : '0;
    assign base     = !s_v ? '0 : s_rep ? s_crc : {t1, t0};
    assign f_d      = flit_build(hdr, s_v ? s_d : '0, base[0 +: CRC_W] ^ crc_hdr(hdr) ^ own, base[CRC_W +: CRC_W] ^ own);
    assign ev_nop   = send && !s_v;
    assign ev_out   = send && s_v;
    assign ev_again = ev_out && s_rep;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            sent_num <= SEQ_LAST; alt <= 1'b0;
        end else if (!run) begin
            sent_num <= ackd;                   // so far has the partner certainly heard from us
            alt      <= 1'b0;
        end else if (ev_out) begin
            sent_num <= s_num;
            alt      <= tell;
        end

    // ------------------------------------------------------------ output with two places in turn,
    // so that r_pl_trdy reaches nothing before it in the same cycle. It comes late, over the wires between the PHY and us: it moves the
    // pointer to the place at the pins, one flip-flop for every 128 bits, and decides nothing about the 4,096 registers of the places.
    localparam int     PARTS = 16;
    localparam int     PART  = FLIT_W / PARTS;
    logic              k_v, k_v_n;              // both places are in use
    logic              o_in, o_next;            // place for the next flit; the pins get another one
    logic [PARTS-1:0]  o_at;                    // place at the pins; it stays there when nothing follows, so the wires do not move
    logic [1:0][FLIT_W-1:0] o_d;
    assign go     = !k_v;
    assign o_next = (k_v || send) && (r_pl_trdy || !r_lp_valid);
    for (genvar p = 0; p < PARTS; p++) begin : part
        ucie_adapter_turn u_at (.clk, .rst_n, .run, .next(o_next), .at(o_at[p]));
        assign r_lp_data[p*PART +: PART] = o_d[o_at[p]][p*PART +: PART];
    end
    assign k_v_n = run && (k_v ? !r_pl_trdy : send && r_lp_valid && !r_pl_trdy);
    assign quiet = !r_lp_valid;                 // the second place is empty then, too

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            r_lp_valid <= 1'b0; k_v <= 1'b0; o_in <= 1'b1;
        end else begin
            o_in       <= !run || (o_in ^ send);
            r_lp_valid <= run && (k_v || send || (r_lp_valid && !r_pl_trdy));
            k_v        <= k_v_n;
        end
    always_ff @(posedge clk) if (send) o_d[o_in] <= f_d;    // send implies that this place is free

    // New flits only when the header stage is certainly free, the window open and no repeat is due.
    // The flit that may be coming in right now counts as if it had come.
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) pl_trdy <= 1'b0;
        else        pl_trdy <= run && fdi_open && !k_v_n && cnt + CNT_W'(pl_trdy) < CNT_W'(SLOTS)
                               && !want_n && left_n == '0 && !rd_v_n;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic [1:0] ready;                          // two clock edges in reset: before that the registers hold anything
    initial ready = '0;
    always @(posedge clk) if (!rst_n) ready <= {ready[0], 1'b1};
    if (RETRY_LG < 2 || RETRY_LG > 7) begin : g_bad $error("RETRY_LG has to be 2 to 7"); end
    a_window: assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) cnt <= CNT_W'(SLOTS));
    a_count:  assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) cnt == seq_dist(newest, ackd) && nxt == seq_next(newest));
    a_ack:    assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) ack_v |-> ack_num != '0);
    // one repeat for each reason: directly behind another it begins only for a Nak that came in between
    a_again:  assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) ev_replay && $past(ev_replay) |-> $past(hit && ack_nak));
    a_start:  assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) start |-> !pl_trdy);
    a_free:   assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) pl_trdy |-> go && !rd_take);
    a_write:  assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) ram_we && ram_re |-> ram_waddr != ram_raddr);
    a_places: assert property (@(posedge clk) disable iff (!rst_n || !ready[1])
        o_at == {PARTS{o_at[0]}} && (o_in == o_at[0]) == k_v && (r_lp_valid || !k_v));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

// Which of two places comes next. Synthesis keeps the module, so it cannot make one flip-flop out of several that hold the same.
(* keep_hierarchy *)
module ucie_adapter_turn (
    input  wire  clk, rst_n, run, next,
    output logic at
);
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) at <= 1'b0; else at <= run && (at ^ next);
endmodule
`default_nettype wire
