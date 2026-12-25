// ucie_adapter_rx: receiving side of the adapter.
//
// A flit is on the FDI in the cycle after the RDI, together with the check of its CRC: sampled at
// edge T, on the FDI after T, taken back with pl_flit_cancel after T+1 if it was not the wanted one.
//
// "In step" means that the next payload flit has to be the wanted number E. After a damaged,
// missing or foreign flit the receiver is out of step: it shows only a flit whose header names E
// itself, which is how every repeat begins, and asks for the repeat once per loss.
//
// Two kinds of flits, told apart by the remainder of the CRC check:
//   remainder 0             plain UCIe: the number stands in the header, or is counted on
//   remainder crc_num(n)    the sender has put the number n into the CRC, see ucie_adapter_pkg.
//                           Every flit then proves its own number, so one that vanishes or comes
//                           twice cannot be mistaken for its neighbour.
//
// 0 is not a number. The open documents do not say what to do with it, so nothing that could lose a flit: an Ack or
// Nak with 0 says nothing (taken for the number before 1, it would release flits that never arrived), and a plain flit
// that calls itself 0 is asked for again. Both are counted with the damaged flits.
`default_nettype none
module ucie_adapter_rx
    import ucie_adapter_pkg::*;
#(
    parameter int ACK_FLITS  = 8,               // an acknowledgement is due after this many flits ...
    parameter int ACK_CYCLES = 16               // ... or this many cycles after the first of them
) (
    input  wire               clk,
    input  wire               rst_n,
    // PHY
    input  wire               r_pl_valid,
    input  wire  [FLIT_W-1:0] r_pl_data,
    input  wire               r_pl_error,
    // protocol layer
    output logic              pl_valid,
    output logic [FLIT_W-1:0] pl_data,
    output logic              pl_flit_cancel,
    // link state
    input  wire               link_up,          // RDI is Active; otherwise start anew, out of step
    input  wire               rx_open,          // the protocol layer listens
    output logic              rx_idle,          // nothing on the FDI and no cancel to come
    output logic              heard,            // a good flit has come since link_up: the partner is Active
    // for the sender: what to tell the partner
    output logic [7:0]        last,             // number of the last good flit
    output logic              nak,              // everything behind it is wanted again
    output logic              due,              // an acknowledgement is due
    input  wire               ack_sent,         // `last` has gone out in this cycle
    // for the sender: what the partner says
    output logic              ack_v,
    output logic              ack_nak,
    output logic [7:0]        ack_num,
    // for the counters, one pulse per event
    output logic              ev_good,          // payload flit kept
    output logic              ev_crc,           // CRC or framing error, or the number 0
    output logic              ev_seq            // good, but flits before it are missing
);
    localparam int PEND_W = $clog2(ACK_FLITS + 1);
    localparam int AGE_W  = $clog2(ACK_CYCLES + 1);

    // ------------------------------------------------------------ first cycle: show and check
    logic             c_v, c_err, c_nop;        // a flit is being checked, framing error, NOP
    logic [1:0]       c_kind;
    logic [7:0]       c_num;
    logic [7:0]       want;                     // E, the number wanted next
    logic [CRC_W-1:0] ref_e, ref_p;             // remainders of a flit with number E and E-1
    logic [CRC_W-1:0] rem0, rem1;
    logic             plain, is_e, is_p;
    logic             take, same, hold;         // E has come; E-1 again, or a NOP after it; in step
    logic             step, step_n;
    logic             in_v, in_nop, in_first;

    assign in_v     = (r_pl_valid || r_pl_error) && rx_open && link_up;
    assign in_nop   = hdr_pid(r_pl_data[HDR_W-1:0]) == PID_NOP;
    assign in_first = hdr_kind(r_pl_data[HDR_W-1:0]) == K_EXPL && hdr_num(r_pl_data[HDR_W-1:0]) == want;

    assign c_kind = hdr_kind(pl_data[HDR_W-1:0]);
    assign c_num  = hdr_num(pl_data[HDR_W-1:0]);
    assign rem0   = crc_body(pl_data[0 +: BODY_W])      ^ pl_data[BODY_W +: CRC_W];
    assign rem1   = crc_body(pl_data[HALF_W +: BODY_W]) ^ pl_data[HALF_W + BODY_W +: CRC_W];
    assign plain  = rem0 == '0 && rem1 == '0;
    assign is_e   = (rem0 == ref_e && rem1 == ref_e) || (plain && (c_kind == K_EXPL ? c_num == want : step && !c_nop));
    assign is_p   = (rem0 == ref_p && rem1 == ref_p) || (plain && (c_kind == K_EXPL ? c_num == last : step && c_nop));
    assign take   = pl_valid && is_e;
    assign same   = c_v && !c_err && is_p;
    assign hold   = take || same;
    assign step_n = c_v ? hold : step;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            c_v <= 1'b0; c_err <= 1'b0; c_nop <= 1'b0; step <= 1'b0;
            pl_valid <= 1'b0; pl_flit_cancel <= 1'b0;
            want <= SEQ_FIRST; last <= SEQ_LAST; ref_e <= crc_num(SEQ_FIRST); ref_p <= crc_num(SEQ_LAST);
        end else begin
            c_v            <= in_v;
            c_err          <= r_pl_error;
            c_nop          <= in_nop;
            step           <= link_up && step_n;
            // NOP flits and flits known to be broken stay here
            pl_valid       <= in_v && r_pl_valid && !r_pl_error && !in_nop && (step_n || in_first);
            pl_flit_cancel <= pl_valid && !take;
            if (take) begin
                want  <= seq_next(want);
                last  <= want;
                ref_e <= crc_num(seq_next(want));
                ref_p <= ref_e;
            end
        end
    // not "if (r_pl_valid)": it comes late, over the wires between the PHY and us, too late for the enables of 2,048 registers. in_v needs rx_open
    always_ff @(posedge clk) if (rx_open) pl_data <= r_pl_data;

    assign rx_idle = !c_v && !pl_flit_cancel;

    // ------------------------------------------------------------ second cycle: what else it says
    logic             d_v, d_ok, d_nop, d_hold;
    logic             d_says, d_nak, d_zero;    // Ack or Nak; Nak; the number in the header is 0
    logic [7:0]       d_hdr, d_num;             // number in the header; number of the flit itself
    logic             d_known;                  // the flit tells its number
    logic             good, gap, old, back, ask;
    logic             asked;                    // this loss has been reported
    logic             seen_v;                   // newest number since then
    logic [7:0]       seen, ahead, gain;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) d_v <= 1'b0;
        else        d_v <= c_v && link_up;
    always_ff @(posedge clk) begin
        d_ok    <= !c_err && rem0 == rem1 && num_valid(rem0) && !(rem0 == '0 && c_kind == K_EXPL && c_num == '0);
        d_num   <= rem0 == '0 ? c_num : num_read(rem0);
        d_known <= rem0 != '0 || c_kind == K_EXPL;                          // a plain Ack flit does not tell
        d_hdr   <= c_num;
        d_zero  <= c_num == '0;
        d_says  <= (c_kind == K_ACK || c_kind == K_NAK) && c_num != '0;
        d_nak   <= c_kind == K_NAK;
        d_nop   <= c_nop;
        d_hold  <= hold;
    end

    assign good    = d_v && d_ok;
    assign ahead   = seq_dist(d_num, want);
    assign gap     = good && !d_hold && d_known && ahead < 8'(MAX_UNACKED);
    assign old     = good && !d_hold && d_known && !gap;
    // The numbers go up until the repeat begins. If they fall back without E, its first flit is lost.
    // A NOP has the number of the flit before it, so an equal number means nothing there.
    assign gain    = seq_dist(d_num, seen);
    assign back    = gap && seen_v && (gain == '0 ? !d_nop : gain >= 8'(MAX_UNACKED));
    assign ask     = (d_v && !good && !asked) || (gap && !asked) || back;

    assign ack_v   = good && d_says;
    assign ack_nak = d_nak;
    assign ack_num = d_hdr;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            nak <= 1'b0; asked <= 1'b0; seen_v <= 1'b0; heard <= 1'b0;
        end else if (!link_up) begin
            nak <= 1'b0; asked <= 1'b0; seen_v <= 1'b0; heard <= 1'b0;
        end else begin
            // the flit one cycle younger knows better: in step means that nothing is missing
            nak    <= !hold && (ask || (nak && !ack_sent));
            asked  <= !hold && (ask || asked);
            seen_v <= !hold && (gap || seen_v);
            heard  <= heard || good;
        end
    always_ff @(posedge clk) if (gap) seen <= d_num;

    // ------------------------------------------------------------ when to acknowledge
    // Repeats of flits we have count, too: the partner has not got our word.
    logic [PEND_W-1:0] pend, pend_0, pend_1;    // flits to acknowledge; after this cycle without and with one more
    logic [AGE_W-1:0]  age;
    logic              more;
    assign more   = take || (same && !c_nop) || (old && !d_nop);    // known late, so it only selects
    assign pend_0 = ack_sent ? '0 : pend;
    assign pend_1 = ack_sent ? PEND_W'(1) : pend == PEND_W'(ACK_FLITS) ? pend : pend + 1'b1;
    assign due    = pend == PEND_W'(ACK_FLITS) || age == AGE_W'(ACK_CYCLES);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pend <= '0; age <= '0;
        end else begin
            pend <= more ? pend_1 : pend_0;
            age  <= (ack_sent || pend == '0) ? '0 : age == AGE_W'(ACK_CYCLES) ? age : age + 1'b1;
        end

    assign ev_good = take;
    assign ev_crc  = d_v && (!good || d_zero);
    assign ev_seq  = gap && !asked && !hold;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic [1:0] ready;                          // two clock edges in reset: before that the registers hold anything
    initial ready = '0;
    always @(posedge clk) if (!rst_n) ready <= {ready[0], 1'b1};
    a_cancel: assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) pl_flit_cancel |-> $past(pl_valid));
    a_shown:  assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) pl_valid |-> c_v && !c_err && !c_nop);
    a_refs:   assert property (@(posedge clk) disable iff (!rst_n || !ready[1])
        ref_e == crc_num(want) && ref_p == crc_num(last) && want == seq_next(last));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
