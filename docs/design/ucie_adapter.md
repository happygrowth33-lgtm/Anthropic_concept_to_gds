> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Design note: die-to-die adapter (`rtl/ucie/ucie_adapter*.sv`)

Marks used below: **[doc]** written source on disk, **[mem]** from memory of the UCIe specification, not checked against the
document, **[own]** our choice. Everything marked [mem] sits in `ucie_adapter_pkg.sv`.

## 1. Bytes of Format 6 (latency-optimised 256 bytes with optional bytes)
| Bytes | Content | Source |
|---|---|---|
| 0, 1 | flit header, written by the adapter | [doc] HBF 5.1.1.3 l. 1014-1016 (adapter fills header and CRC); AoU core sends 00C0h there (`AOU_TX_CORE.sv` l. 2439) and reads only bits [7:6] of byte 0 |
| 2-125 | useful bytes (124) | [doc] AoU `AOU_RX_CORE.sv` l. 236 (granules, MsgStart in 62-65) |
| 126, 127 | CRC of the first half | [doc] AoU `AOU_RX_CORE.sv` l. 236 "126-127 CRC", `AOU_TX_CORE.sv` l. 2719; HBF l. 1016 "with each 128B" |
| 128-253 | useful bytes (126), 128/129 are the MsgCredit of AoU | [doc] AoU `AOU_TX_CORE.sv` l. 2723 |
| 254, 255 | CRC of the second half | [doc] same line; 124 + 126 = the 250 useful bytes of the brief |

Header [mem], except the protocol identifier [doc: AoU MAS architecture l. 913-929]:
```
byte 0  [7:6] protocol identifier: 00 NOP flit of the adapter (body all zero), 11 streaming   [5] stack 0   [4] 0   [3:0] S[7:4]
byte 1  [7:6] 00 explicit: S is the flit's own number   01 Ack of S   10 Nak: S is the last good flit   [5:4] 0   [3:0] S[3:0]
```
CRC [mem]: x^16+x^15+x^2+1 = (x+1)(x^15+x+1), start value 0, not inverted. Bit b of byte i of a half stands for x^(8i+b); the 126
bytes are filled up with two zero bytes 126/127 at the high end. Low CRC byte in byte 126/254, high one in 127/255.
What it finds, counted over the whole flit with the reference (test `crc_strength`): every 1-, 2- and 3-bit error of a half; whatever a
single lane does during a flit (a stuck lane can never slip through); any pattern on 8 neighbouring lanes in one unit interval. All 64 lanes hit
in one interval: 2^-16 slip through. Bursts up to 16 bits in bit order are found except one pattern in each of 12 positions
where the burst runs from the payload into the CRC bytes (the bit order of the CRC bytes is not the continuation of the payload).

## 2. Numbers, acknowledgements, repeats
[mem] UCIe uses the retry of PCIe flit mode with 8-bit numbers: 1..255, then 1 again (0 is not used), at most 127 flits unacknowledged,
no selective Nak. An Ack/Nak flit does not carry its own number: the receiver counts it on ("implied"). Explicit flits come at least
every second time; the first flit of a repeat is explicit. A NOP has the number of the last payload flit and is never repeated.

**Hole in that scheme.** If a flit vanishes without a trace (or comes twice) and the next one is an Ack flit, the receiver counts on and
takes the wrong flit as the missing one: data lost or doubled, uncancelled. The brief forbids that. [own] extension "number in the CRC":
the sender puts the flit's own number in place of the zero byte 126 when it calculates each CRC (the byte itself is not sent, the layout
does not change). A wrong number then looks like a wrong CRC, and the receiver can read the number back from the two equal remainders
(24 bits of check remain). No agreement is needed: a plain flit leaves remainder 0, a numbered one never does (0 is not a number), so the
receiver tells the two apart flit by flit. A side only announces "I understand numbered flits" with a vendor-defined sideband message
(allowed by HBF l. 1005-1006); a sender that has not heard the announcement sends plain UCIe. Not chosen: number in the three reserved header bits (blind for 8 lost flits), number XORed onto the CRC bytes (a hit
on lane 62 flips the same bit in both halves).

Receiver, E = next number wanted. The flit is shown at the FDI in the cycle after the RDI, checked in that cycle, cancelled in the next.
| Flit | Reaction |
|---|---|
| payload, good, number E | keep; E+1; acknowledgement due |
| CRC or framing error | cancel if shown; discard state; Nak(E-1) |
| good, number newer than E (gap), or a NOP that names E or more | cancel; discard state; Nak(E-1) |
| payload, good, number older | cancel; acknowledge again (our Ack was lost) |
| good NOP or repeat with number E-1 | in step again: nothing is missing, leave the discard state, withdraw a Nak not yet sent |
| plain and explicit, calls itself 0 | like a CRC error: that number does not exist |
| good Ack or Nak with the number 0 | the flit counts, its acknowledgement says nothing; counted with the CRC errors |
In the discard state a flit is shown only if its header says "explicit, E"; so there is one cancel per loss. Nak once per loss; a second
one only if the numbers jump back (the repeat has begun and its head is missing). Ack/Nak fields of every good flit count, also while discarding.

Sender: a payload flit gets number and buffer place when it is accepted. Ack type on every second payload flit (first of a repeat
explicit). NOP only when no payload is ready and a Nak is due, or ACK_FLITS flits are unacknowledged, or ACK_CYCLES have passed.
An Ack/Nak frees everything up to S; numbers outside the window are ignored, and so is 0. (Until 25 December the distance of 0 was calculated like that of
255: with 253..3 unacknowledged an Ack of 0 released 253..255. Our own sender never writes 0, a foreign or broken one might; found by the outside
review of the repository, 3.1. The open texts do not say what a receiver does with a forbidden number; dropping and counting is the safe side.) Nak, or REPLAY_TMO cycles without progress, repeats
everything unacknowledged from the buffer; new flits wait. A repeat begins one cycle after its reason and needs no other condition: `pl_trdy` falls in the same
cycle as the wish rises, so no flit comes in while it begins, and a flit accepted just before is written to the buffer in time, one cycle before the earliest read. (REPLAY_TRIES + 1) x REPLAY_TMO cycles without any progress, which is the time of that
many repeats in vain: Retrain; after RETRAIN_TRIES of those without progress: LinkError. Time decides and not a count of repeats, because
several Naks in a row (doubled flits) restart a repeat before its first flit can have been acknowledged: with a counter a test with
doubled flits had needless Retrains. The CRC of the payload is calculated once and kept with the flit in the buffer, header and
number are added to it linearly when it is sent: a bit that flips in the RAM is therefore found by the receiver.
A time-out in the very cycle in which a Nak starts a repeat is void: one loss, one repeat. (Found by the formal proof, 13:45; before, a second repeat began right behind the first. A Nak
that comes in that cycle or later counts for itself, because the sender cannot know what it stands for.)

## 3. Size of the retry buffer
Edges for a flit accepted at T, D = cycles from RDI to RDI: on the RDI T+2, at the other adapter T+2+D, shown at the FDI one edge
later, so **FDI to FDI = D + 3**. Checked and counted at +1, Ack in the output register at +2, on the RDI at +3: T+5+D. Back at T+5+2D, window
freed at +2, `pl_trdy` at +3, next flit accepted at +4: T+9+2D. Needed for one flit per cycle:
**places >= 2 D + 9 + (ACK_FLITS - 1)** with traffic in one direction only (a flit may wait for 7 others until it is acknowledged), and
**2 D + 10** with full traffic both ways, where every second flit carries an acknowledgement. ACK_FLITS = 8: D = 8 (11 cycles FDI to FDI as in the
link tests) needs 32 and 26, D = 20 needs 56 and 50. 64 places (RETRY_LG = 6, 16 KB per direction) are enough up to D = 24 one way and D = 27 both
ways; 127 (RETRY_LG = 7) up to D = 55 and 58. The test `throughput` checks both formulas for 25 wire latencies.

## 4. State machine
```
 RESET --RDI in-band presence--> WAKE --wake ack--> PHYUP --RDI Active--> PARAM --capabilities fit--> PROTUP
   PROTUP: pl_inband_pres, pl_clk_req; clock and wake answered, lp_state_req = Active --> SHAKE
   SHAKE: Req.Active out; partner's Req.Active in -> pl_rx_active_req, lp_rx_active_sts -> Rsp.Active out;
          partner's Rsp.Active in, or a good flit from it --> ACTIVE
   ACTIVE --RDI leaves Active--> STALL: pl_stallreq, lp_stallack --> CLOSE: the last flit has been judged -->
          TRAIN: FDI state Retrain, rx-active withdrawn, stall released; RDI Active again and protocol layer asks for Active --> SHAKE
   any state --PHY error, LinkReset or Disabled at the RDI, lp_linkerror, wrong capabilities, 8 ms without answer, 8 ms in L1, L2 or Reset at the RDI,
               repeats exhausted, partner alone reset--> ERROR (until reset)
```
The RDI has its own small machine (NOP -> Active, Retrain on demand, stall answer), so a retrain in any state above is survived.
PARAM also waits for the partner's vendor message, which is sent before the capabilities: if it got lost, it is asked for again every SB_REPEAT cycles.
Only SB_HOLD cycles after the first capabilities have come the partner is taken for one of another make and gets plain flits. (Before, one lost
vendor message left one direction without numbers for good, and nobody noticed; outside review 3.6.)
The parameters are exchanged once, not after a Retrain. Sideband messages [doc: Berkeley `SidebandMessageEncodings.scala`]: AdvCap.Adapter,
LinkMgmt.Adapter0.Req/Rsp.Active, vendor-defined; a request is repeated every SB_REPEAT cycles [own], every request is answered, also a repeated one.

**Wishes of the partner that we refuse** (requirement trace of 25 December, 16:23; codes and times [doc: Berkeley `SidebandMessageEncodings.scala`, `UcieTiming.scala`,
`AdapterLSMResponder.scala`]). There are no power states here. Until 16:40 a LinkMgmt.Adapter0.Req.L1 or .L2 (03h/04h, 03h/08h) was passed over: our link stayed Active, but the partner got no answer and gives
the link up after its 8 ms. Now it gets LinkMgmt.Adapter0.Rsp.PMNAK (04h/02h) after 1,000 cycles; 1 to 2 us after the wish are allowed. Nothing else changes: no state, no
flit waits, whatever goes on (repeat, Retrain, bring-up). Wishes that come while one is open share its answer; one that comes with the answer gets its own. After LinkError nothing is answered; only what was decided in the very cycle of the error still goes out, at most one message of each kind, and it changes nothing. Our
answer in a Retrain waits its 1,000 cycles, too; the Berkeley adapter gives it at once there [own choice: one rule for all states]. ParityFeature.Req (07h/00h, link test with parity while the link runs) gets ParityFeature.Nak (08h/01h)
at once. Req.LinkReset and Req.Disable get no answer: the partner's time limit takes the link down with LinkError, which is what it wanted, only later.

**States of the RDI we have not asked for.** The request of the adapter is always Active or Retrain, so its PHY has to refuse a wish of the other PHY for L1 or L2 by itself (Berkeley `RDIStateMachine.scala` does so);
it may then show Active.PMNAK (3), which is Active for us. LinkError (A), LinkReset (9), Disabled (C) and `pl_trainerror` end the link at once (cause 1). Anything else but Retrain, thus L1 (4), L2 (8), Reset (0) or a code without a name,
is treated like the begin of a Retrain: the FDI shows Retrain, the PHY gets no request and then a request for Active, which wakes a PHY out of L1 and L2; if Active does not come back within SB_LIMIT cycles: LinkError, cause 1. (Before
16:40 this wait had no end.) A Retrain itself has no limit here: the time a training may take is known to the PHY, and it ends it in Active or LinkError. Before the first Active there is no limit either.

**Late inputs.** In the layout the RDI crosses a band up to 450 ps wide without a register, so 350 ps are left on our side. The state machine therefore sees state, presence, wake answer and training error one cycle later, through a register;
only `tx_en` and the receiver's `link_up` take the state directly, because a flit must not leave or count one cycle too long. `r_pl_trdy` moves only the pointer to the place at the pins (`ucie_adapter_tx`, by the
layout engineer of the host side).
`lp_valid` and `lp_irdy` come late, too, because `hbf_link_dev` makes them from our `pl_state_sts` in the same cycle. So the 2,048 registers of the header stage load with `pl_trdy`, which is 1 only if the stage is free (`a_free`);
without a flit `s_v` becomes 0 and nobody looks at what was caught (since 17:45, engineer of the host side, proven equal at the pins). Price: at rest their clock runs, as that of the receiver's data register does.

**Damaged sideband packets** (outside review 3.2). The length of a packet follows from its opcode, and that is needed before the parity is known. A bit flips on
the wire; the PHY behind it cuts the groups of 64 bits into packets with the same received opcode, and what it hands over and counts as one credit is what we count as one.
So the credits always fit: PHY, splitter of the base die and adapter only have to use the same table of opcodes (HBF table 14). Cutting by the message code instead would lose
that. But a header that has lost the bit "data follow" leaves its data behind as a packet of their own, and these may read like a sound Req.Active. Rule: nothing behind a header with
wrong parity is believed until the last 64 bits, read as a header, are sound and bring no data; behind them a packet begins, whichever way one cuts. A damaged
message so costs itself and mostly the next one, and one repeat at bring-up. The open texts give no rule for the adapter: the HBF specification is silent, the Berkeley adapter takes the link down
at a parity error, their sideband node drops the packet and returns a credit. Ours drops, counts (`n_sb_err`), returns the credit, and the sender repeats.
A PHY that drops damaged packets itself has to drop the group behind a damaged header, too: the adapter then does not see the header that should make it doubt.
One parity bit covers the 64 bits of data, so garbage passes for sound every second time, and only the capabilities bring data. If they do not fit, they are asked for once more and believed only
the second time in a row (cause 3); silence after the first has the same cause. Once they have fitted, later ones do not count. (Found on 25 December, 14:53, by `sideband_losses` with SEED=2: one
garbled message ended the bring-up with LinkError; a late one could have ended a running link.)

**One die reset, the other not** (HBF register BUCR, type 00, l. 3117-3119, resets PHY and adapter of the base die only). The fresh side begins with number 1
and its first Nak names 255 as the last good flit. If 255 happens to lie in the window of the other side, that side would drop flits that never arrived,
without an error. A PHY that takes the link down on both sides prevents this; the adapter does not rely on it [own]: a partner that asks for our
capabilities (bit "want" of our vendor message) after it had asked for Active must have been reset -> LinkError, cause 6. No flit can have gone
out before that, because a side only sends after the partner's Req.Active. Test `partner_reset`.

## 5. Why it cannot deadlock
1. The receiver never waits: it takes a flit in every cycle, whatever the sender does. Sideband packets are consumed as they come; the credit goes back at once.
2. An acknowledgement needs no buffer, no credit and no payload: it travels in a NOP when there is nothing else, and NOPs are not repeated or acknowledged.
3. So the sender's window always opens again if flits get through. If they do not (Ack, Nak, repeat lost in any combination), the timer
   starts a repeat; the time without progress is bounded and ends in Retrain and then in LinkError, never in a silent stop.
4. New payload waits for a repeat, a repeat never waits for payload. A stall request does not wait for `pl_trdy`: flits in the output register
   are dropped, they are still in the buffer.
5. Bring-up: both sides send first and wait afterwards, no message is sent only in answer to something the partner sends only in answer
   (Req.Active is spontaneous, Rsp.Active depends only on the partner's request and the own protocol layer). Lost messages are asked for again.
6. A side that hears a good flit knows that its partner is Active, so it may acknowledge, and go to Active itself, before the partner's Rsp.Active has
   crept in over the slow sideband, or if that was lost. Without this rule the partner's repeats would run out during bring-up.
7. An answer (Rsp.Active) from before a Retrain must not pass for the answer to the new request. This side would send to a partner that does not listen
   yet; and if its new request got lost, it would not repeat it, and the partner would wait for it without end. (Found by the outside review of the
   base die, finding 6; this note had claimed before that it costs only time.) So an answer that comes while the RDI is not Active is ignored: our
   request goes out only when it is. Against one that comes later still there is a **rule for the PHY: after a Retrain the RDI becomes Active only
   when the sideband of both directions is empty** [own; a PHY that arranges the return to Active with its own messages on the same sideband keeps
   it anyway]. The rule covers what waits in front of the PHY, too (our `due` bits, `hbf_sbreg` in the base die): a packet waits there only while the
   PHY holds four others, so when the PHY is empty nothing old is left. Then a fresh answer proves that the partner has our request: no wait is left open.
   Behind the PHY the adapter needs 3 cycles from the last word on. In both dies the multiplexer for register accesses (`hbf_sbreg_mux`) stands in between and hands on whole packets only: with it, 8 cycles are needed
   (found on 26 December). In `hbf_sbreg` a message can wait longer, behind a register request of the other die.
   A PHY that breaks the rule: flits sent too early are repeated, none is lost. If the new request gets lost as well, the time limit now also runs
   while the partner's request is missing behind its answer: LinkError, cause 4, instead of a silent stop. This limit counts only between two adapters
   of our kind, because another make may answer before it asks.
   Tests `lost_request`, `late_answer`, `retrain_any_time`. The bench marks flits that come before the protocol layer listens (flag 8) and forbids them
   in every run.
