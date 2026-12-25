> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Notes: die-to-die adapter of one UCIe-A x64 module (`rtl/ucie/ucie_adapter*.sv`)

State: the RTL is finished; the last complete runs are going on, results of older sources are marked (*). One adapter per die and module, 1 GHz, 256 bytes per cycle and direction, between `hbf_link_core` (FDI) and
the PHY (RDI). **The PHY is a behavioural model** (`tb/ucie/adapter/rdi_model.sv`: delay, damaged, lost and doubled flits, framing errors, sideband, Retrain, LinkError).
The UCIe specification was not at hand: what comes from memory is in section 7. S = $S. All commands run in the clone `$S/ucie_repo`
after `export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/ucie_a JOBS=1`; `run.py` stands for `python tb/ucie/adapter/run.py`; result files are in `results/`.

## 1. Requirements
| # | Requirement | Source | Status |
|---|---|---|---|
| 1 | Flit format 6, streaming; adapter writes header and one CRC per 128 bytes, 250 bytes pass unchanged | HBF v0.7.0 5.1.1 l. 959-960, 5.1.1.3 l. 1009-1017; brief ucie.md, "What the adapter has to do" 1 | met |
| 2 | One flit per cycle without gaps; number; retry buffer with its RAM outside; NOP flit when only an acknowledgement is due, never kept | ucie.md, same, 1 | met |
| 3 | Hand over at once, take back with `pl_flit_cancel` in the next cycle; ask once per loss; nothing wrong, missing, doubled or out of order stays uncancelled | ucie.md, same, 2; Targets, "Errors" | met, up to what 16 CRC bits can see (section 5) |
| 4 | Repeat from the first unacknowledged flit; timer; Retrain after a bounded time without progress; then LinkError | ucie.md, same, 3 | met |
| 5 | Parameter exchange over the sideband, Active, rx-active and stall handshakes, Retrain, LinkError as `hbf_link_core` and `tb/link/d2d_model.sv` demand | HBF 5.1.1.2 l. 999-1006; ucie.md, same, 4 | met |
| 6 | Counters for software | ucie.md, same, 5 | met |
| 7 | 192 GB/s read data at the AXI ports through `hbf_link_host/dev` | HBF table 2 l. 582-589; ucie.md, Targets | met: 219.4 GB/s |
| 8 | Lowest reasonable latency; retry buffer sized for the round trip | ucie.md, Targets | met: 3 cycles for both adapters together |
| 9 | 1,000 ps in 7 nm, aim 1.15 GHz after synthesis without wires; no combinational path from input to output | ucie.md, Targets; common.md rule 3 | met: 824.9 ps |
| 10 | Reference in Python, the tests of `tb/link` over two adapters, planted bugs | ucie.md, Tests; common.md rule 4 | met: planted bugs: 74 of 74 caught by the tests named for them |
| 11 | Reset of PHY and adapter of the base die alone (register BUCR, type 00) must not lose data silently | HBF 5.9.2.5 l. 3117-3119; own reading | met: LinkError, cause 6 |
| 12 | Link power management (L1, L2) | HBF 5.1.1.2 l. 999-1000 | not met, not asked for by the brief |
| 13 | Register access over the sideband, mailbox, link capability registers | HBF 5.8 l. 2596-2598, 2607-2610; 5.1.1.3 l. 1010-1012 | not in the adapter; `hbf_sbreg` of the die level |

## 2. Architecture
```
 FDI                                   ucie_adapter (hardened)                                RDI
 lp_data --> [number, place] --> [header + CRC] --> [output, 2 places] --> r_lp_data            2 cycles
                   |                  ^  | write        ^ Ack, Nak or own number
                   v                  |  v              |
             window, timer      retry buffer (RAM, outside)      `last`, Nak, due
                   ^ Ack, Nak of the partner             |
 pl_data <-- [register] <------------------------------- | ------------ r_pl_data                1 cycle
 pl_flit_cancel <-- [CRC and number, one cycle later] ---+
 states  <--> ucie_adapter_lsm <--> ucie_adapter_sb <--> sideband packets; RDI states <--> PHY
```
`ucie_adapter_pkg` every constant from outside with its origin, CRC, sideband packets. `_tx` number, header, CRC, window, repeat, timer, NOPs. `_rx` show, check, cancel, Ack/Nak.
`_lsm` link management. `_sb` messages, parity, credits. `ucie_adapter` is the module to harden; `ucie_adapter_wrap` adds `ram_1r1w` of 64 x 2,032 bits (what the brief calls `ucie_d2d`).
**Numbers** 1..255, then 1 again; at most 127 unacknowledged. Every second payload flit carries Ack or Nak instead of its own number, the first after a start or repeat
always its own. 0 does not exist: a flit that calls itself 0 is asked for again, an Ack or Nak of 0 says nothing; both count in `n_crc_err`. NOP flits only when no payload is ready and a Nak is due, 8 flits wait (`ACK_FLITS`) or 16 cycles have passed (`ACK_CYCLES`).
**Number in the CRC (own extension).** In UCIe's scheme an Ack flit does not tell its own number: if a flit vanishes or comes twice and an Ack flit follows, the receiver takes the
wrong flit for the right one. So the sender puts the number into the CRC calculation in place of the zero byte 126; the bytes on the wire keep their layout. The receiver reads the number
back from the remainder and tells plain from numbered flits by itself. Announced by a vendor-defined sideband message (allowed by HBF l. 1005-1006); a partner that does not
announce it gets plain UCIe flits. A lost announcement is asked for again; only `SB_HOLD` after its capabilities a partner without one counts as another make. `NUM_IN_CRC=0` turns it off.
**Damaged sideband packets** are dropped and counted (`n_sb_err`), the credit goes back, the sender repeats. Packets are cut by the received opcode, as the PHY cuts them, so the credits fit in any case. Nothing behind a header
with wrong parity is believed until it is certain again where a packet begins: a header that has lost the bit "data follow" leaves data behind that may read like a message. The open texts have no rule for such packets nor for the
number 0 (the Berkeley adapter takes the link down at a parity error): this is our choice for the safe side. Two wrong bits pass the parity: capabilities that do not fit are believed only the second time in a row, and not at all once good ones have come.
**CRC of the payload** is calculated once and kept with the flit; header and number are added when it is sent (the CRC is linear). So the receiver finds a bit that flips in the retry RAM.
**No deadlock:** the receiver never waits; an acknowledgement needs no buffer and no credit; a repeat never waits for new flits; time without progress is bounded ((4 + 1) x 375 cycles, then
Retrain, then LinkError); every sideband request is repeated and every one answered. States and the full argument: `$S/work_ucie_a/design.md`.

## 3. Interface
FDI: names of `hbf_link_core`. RDI: table of the brief with prefix `r_`. RAM: `ram_we/waddr/wdata`, `ram_re/raddr`, `ram_rdata` one cycle after `ram_re`, kept until the next read. `rst_n` is
asynchronous; its release has to be synchronous to `clk` outside. Software: `err_cause` (1 PHY, 2 protocol layer, 3 capabilities, 4 no answer, 5 repeats and Retrain in vain, 6 partner alone reset),
`num_mode`, ten 48-bit counters `n_*`.
**Two rules for the PHY.** (1) After a Retrain it shows Active only when all sideband messages of both directions from before have been delivered (sideband empty), at least 3 cycles after their last word. A PHY that arranges the return to Active with messages of its own on the same sideband does
so anyway. If it is broken: flits sent too early are repeated; if a request is lost at the same moment, LinkError with cause 4 after `SB_LIMIT`. (2) It
cuts sideband packets by the received opcode (HBF table 14) and hands over damaged ones, too. One that drops them itself has to drop the 64 bits behind a damaged header as well.
| Parameter | Default | Meaning |
|---|---|---|
| `RETRY_LG` | 6 | 64 flits. Rule: places >= 2 D + 9 + (ACK_FLITS - 1), D = cycles from RDI to RDI; with full traffic both ways 2 D + 10 |
| `REPLAY_TMO` | 375 | cycles without progress until a repeat starts by itself; longer than the round trip 2 D + 9 + ACK_CYCLES |
| `REPLAY_TRIES`, `RETRAIN_TRIES` | 4, 1 | (4 + 1) x 375 cycles without progress: Retrain; once more: LinkError |
| `SB_REPEAT`, `SB_HOLD`, `SB_LIMIT` | 1, 4, 8 million | request repeated, "not yet" sent, link given up; cycles (1, 4, 8 ms); 2,000 / 8,000 / 16,000 in the bench |


## 4. Measured
Simulation in Verilator, two adapters over the PHY model; D = cycles from RDI to RDI. Cycles are nanoseconds.
| What | Value | Command, file |
|---|---|---|
| Function | 42 of 42 tests pass; `retrain_any_time`, `retrain_and_losses`, `late_answer`, `sideband_losses` also with SEED=1, 2, 3 | `run.py func`; `ucie_adapter_tests.json` |
| Tests of `tb/link` over two adapters (*) | 27 of 27; bandwidth test 12 of 12 | `LINK_FROM=<repository with the newest tb/link> run.py link`, `... link bw`; same file |
| Read data at the four AXI ports, 64-beat bursts (*) | **219.4 GB/s** (3 ports 192.0; 10 % writes: 219.4 + 23.4) with 11 cycles FDI to FDI; 212.8 at 30, 159.7 at 40 | `ucie_adapter_link_bandwidth.json` |
| The same with one flit in 1,000 / 200 lost (*) | 210.0 / 181.0 GB/s | same |
| One flit per cycle and direction (*) | no gap up to D = 24 one way, D = 27 both ways with 64 places; formula of section 3 holds for all 25 latencies | `run.py rate`; `ucie_adapter_rate.json` |
| Latency FDI to FDI | D + 3: 4 / 11 / 23 cycles at D = 1 / 8 / 20 | same |
| NOP flits | none with traffic both ways; 0.125 per cycle on the empty return direction | same |
| One broken flit (*) | 27.5 cycles of bandwidth at D = 8; that flit takes 39 instead of 11 cycles, 26 flits are repeated; a lost last flit waits for the timer, 422 cycles | same |
| Broken flits 1/1,000, 1/100, 1/30 | 0.97, 0.76, 0.43 flits per cycle | same |
| Bit error rate 1e-15 (**calculated**) | 2.05e-12 of the flits broken, one repeat in 488 s per direction, 5.6e-11 of the bandwidth | same |
| Reset to Active; Retrain | 1,024 and 553 cycles with 120 cycles of sideband latency; dead line: Retrain after 1,889, LinkError after 4,054 cycles | same |
| Flits lost or doubled with plain UCIe flits (`NUM_IN_CRC=0`) (*) | wrong data without cancel in 20 of 20 runs with 37 lost and 20 of 20 with 36 doubled flits; with the number in the CRC none | `run.py plain NUM1=0`; `ucie_adapter_plain_NUM10.json` |
| Planted bugs | 74 of 74 caught by the tests named for them; the first runs had missed 8, see below | `python tb/ucie/adapter/mutate.py`; `ucie_adapter_mutants.json` |
| With the RTL of the logical PHY (02:36, before it was put aside; both in the version of that hour) | 7 of 7 tests down to the lanes, 13 to 15 cycles FDI to FDI | `run.py phy`; `ucie_adapter_phy.json` |
(*) made with the RTL before its last small changes (05:07 and 06:36 UTC: the cycle in which a repeat starts; 09:50: an old answer after a Retrain; 12:30: number 0, vendor message, damaged headers; 13:55: a Nak at the time-out; 15:00: garbled capabilities).

How it is tested: a scoreboard compares all 250 bytes of every flit at the FDIs; the Python reference (`adapter_ref.py`, written from the design note, CRC once more bit by bit) reads every flit at both RDIs and predicts
flit by flit what the receivers show and cancel, also across a Retrain; assertions check FDI and RDI (`link_rules.sv`, with all rules of `d2d_model.sv`); registers start with random contents. Tests: every single bit of a flit,
bursts, lanes, lost and doubled flits, framing errors, errors in acknowledgements, Naks and repeats, acknowledgements of other flits with a CRC that fits, a dead direction, a stuck lane, wrong bits in the retry RAM, single flits at
every distance, Retrain and LinkError at any moment, lost and foreign sideband packets, each bit of each sideband message, a protocol layer that answers late, resets of both dies and of one.
**What the planted bugs taught:** the first runs of the list missed 8 bugs. Five times the tests had a gap (a protocol layer that answers at once; no lone flit; no false acknowledgement; no prediction across a Retrain; no repeat that loses
its own end): closed. Twice the condition that was taken away had never been needed: it is gone from the RTL, a repeat now begins one cycle earlier. One bug was planted so that it did nothing: now it is the old fault itself. Closing the
gaps found one fault in the RTL: a repeat started by the timer began twice, so `n_replays` counted it double; no flit was ever wrong. Corrected, test `last_flits`. 
**What an outside review found** (`review/die/reviews/2026-12-25_die.md`, findings 6 and 9): the same double start, and one fault that the tests had passed: a `Rsp.Active` from before a Retrain counted as the answer to the next request. That side
began too early, and if its new request got lost, the other side waited for it for ever and noted no cause. The reference had been told to accept flits that come too early after a Retrain; now it forbids them in every run. Corrected: such
an answer is ignored while the RDI is down, section 3 has the rule for the PHY, and the one wait that had no time limit has one. The reviewer's tests belong to the set now (`test_review_adapter.py`), and a
random test for this whole kind of fault: Retrains at any moment while messages get lost, with many flits, few or none (`retrain_and_losses`). It finds the old fault without the reviewer's test. Three more bugs are planted.
**What the outside review of the repository found** (state of 05:34; section 3 of it, answers in `$S/pr1/answers/adapter.json`): two known faults, repaired by then (3.3 the old answer, 3.7 the double start), and three new ones that the tests had passed.
3.1: an Ack of the number 0, which does not exist, released flits that had not arrived; reference and PHY model had the same gap. 3.6: if the one vendor message got lost, one direction ran without numbers for good, unnoticed. 3.2: data behind a
damaged header could be read as a message; the double credit they saw does not exist, because their bench (and my model until then) flipped the bit behind the place where the PHY cuts the packets. Corrected in RTL, reference and model; tests
`number_zero`, `vendor_message_lost`, `sideband_bits`, `data_as_message`, `old_answer`; 12 bugs more are planted, among them the old states. The old states of 3.1, 3.3 and 3.7 also fail with all assertions switched off (`+verilator+noassert`).
**What a formal proof found** (`$S/formal`, properties by another engineer, sender and receiver of one end): if a Nak came in the last cycle before the time-out, two repeats began in a row and `n_replays` counted both; no flit was wrong or lost. My tests had never hit that one cycle.
Corrected at 13:55, test `nak_at_the_time_out`, planted as a bug. The strict property (a repeat started by a time-out needs a full quiet time of its own) fails on the old file and is proven for all times on the new one at a small size (4 places, time-out 6);
the real size (64 places, 375) passed on the file before and is still running on the new one. Not covered by the proofs: the arithmetic of the CRC, the output register to the PHY, link management and sideband.
**What other random numbers found** (`sideband_losses` with SEED=2, 14:53): garbled capabilities whose one parity bit fitted by chance ended the bring-up with LinkError. Corrected: asked for once more; test `garbled_capabilities`, three more bugs planted.

## 5. What the CRC sees (calculated exactly with the reference, test `crc_strength`)
Always found: 1, 2 or 3 wrong bits in a half; everything one lane does during a flit, so a stuck lane never gets through; any pattern on 8 neighbouring lanes in one unit interval.
Not always: all 64 lanes hit in one interval 2^-16; bursts up to 16 bits in bit order except one pattern in 12 positions each, where the burst runs into the CRC bytes. The number takes 8 of the 32 check bits:
a flit is accepted only with the one number that is wanted, so for that decision all 32 bits count.
The tests met this limit once: with SEED=4 `retrain_any_time` handed over a wrong flit, 102 wrong bits in three unit intervals of one half, and the reference found its CRC right, too. No receiver can tell such a flit. So the PHY model now draws damage that
no CRC can show once more and logs it (`UNSEEN`; not once in the function tests of today with all seeds), and every wrong flit in a test is a fault of the design.

## 6. Synthesis, ASAP7 typical, 1,000 ps, no wires, no layout (`$S/work_ucie_a/synth.sh 1000`: `flow/run_orfs.sh ucie_adapter asap7 1000 60 synth`, `flow/synth_sta.sh`)
(*) **Slowest path 824.9 ps = 1,212 MHz; 7,798 um2**; 57,752 cells, of these 9,127 flip-flops (35 % of the area) and 13,298 XOR/XNOR for the CRCs (`ucie_adapter_synth.json`).
Runs with nearly the same source gave 783.6 and 824.9 ps: about 5 % is noise of the mapping. Path: `u_rx.ack_num[0]` -> `u_tx.tmo[2]`(does the acknowledgement free flits, and is the timer to start again).
Retry RAM (not synthesised): 130,048 bits x 0.043 um2 per bit (assumption of the project, a lower bound for a RAM that is 64 words deep and 2,032 bits wide) = 5,592 um2; made of flip-flops it would be 38,000 um2 and more.
Sixteen adapters: 0.125 mm2 of logic + 0.089 mm2 of RAM on each of the two dies. For one module this is a strip 34.4 um deep along its 388.8 um edge, 3 % of the depth of its bump field (about 1.06 mm, `facts_bumpmap.md`).

## 7. From memory of the UCIe specification, not checked against the document (all in `ucie_adapter_pkg.sv`, marked [mem])
Places of number, kind and stack in the header; codes explicit 00, Ack 01, Nak 10; numbers 1..255, at most 127 unacknowledged; implied number of Ack flits; CRC x^16+x^15+x^2+1, start 0, not inverted, bit and byte
order; capability bits retry (5) and format 6 (27). From the Berkeley code: sideband packets, parity, message codes, capability bits streaming (4) and stack 0 (7). From the AXI-over-UCIe core: positions of header and CRC bytes, protocol
identifiers. A foreign adapter will not work with ours before these are checked; two of ours always agree.

## 8. Assumptions
Both dies carry this adapter. The PHY delivers flits in order, whole sideband packets, and returns no more credits than it got; it resets its sideband together with the adapter. One clock per die, 1 GHz, same average
frequency on both sides (the PHY bridges the phase). The PHY keeps the rule of section 3 for the return from a Retrain. 1, 4 and 8 ms for the sideband are ours, after the 8 ms that UCIe allows for a state (from memory).

## 9. For the die level
- `hbf_sbreg` between adapter and PHY: the adapter sends four packets at bring-up and two per Retrain (opcodes 10010b with 2 words, 11011b with 4; dstid 101b), more only if some get lost. All other packet types of HBF table 14
  may reach it: it passes over them and returns their credit (test `foreign_packets`); it uses only those two opcodes with dstid x01b, right parity and its own codes. Data of a packet are always two words.
- **Rules for the PHY (section 3) and for its models:** the newest `tb/hbf_die/phy_model.sv` (15:27, by the die engineer) keeps both; older copies return to Active after a fixed time and flip sideband bits behind the cut.
  `hbf_sbreg_mux` has the same rule against data behind a damaged header (version of 12:41, md5 330845e1; the adapter cannot do it for it, because it does not see the damaged header of a register request). On the way out `hbf_sbreg`
  keeps the order. On the way in a message for the adapter can wait in it behind register requests until those before are served (normally tens of cycles; if the channel does not answer, up to `CSR_LIMIT` = 65,536 each): then an old answer can still come late. That costs repeated flits, nothing is lost (test `late_answer`).
- LinkError is final: adapter, protocol layer and the other die need a reset. A reset of one die alone ends in LinkError on the other (`err_cause` 6), which tells the fresh one: reset both. `shutdown` can drive `lp_linkerror`.
- `err_cause` 6 is event code 12 of the die level since 15:27 (`hbf_base_die_ch.sv` md5 1df4a96d); in older copies the cause shows only in `lk_stat[0]`.
- The reset of the adapter needs no clock, only its release does. A PHY that stops `clk` during a reset is no problem for this block (for synchronous resets above it, see finding 4 of that review).
- The counters `n_*` run on and wrap; they are registers in `clk`, for other clocks take a snapshot.

## 10. Open points
- No L1/L2, LinkReset, Disable, runtime link test, second stack, register access or mailbox. The vendor-defined message carries no vendor number: we have none.
- The bandwidth falls with more than 27 to 30 cycles FDI to FDI: then `RETRY_LG=7` (127 places, D = 55 one way).
- When the link stops or ends, a flit that waits for `r_pl_trdy` is withdrawn. UCIe's text on that was not at hand.
- Timing is without wires and clock tree; 2,048-bit buses along the module edge need a layout. No scan, no power figure.
- The link tests run with the PHY model; nothing was measured on silicon or with a foreign adapter.

## 11. Wishes elsewhere
None are needed for this block. Copies of the adapter elsewhere are older if `run.py version` there does not say rtl c4bb6336. `third_party/ucb-ucie/README` could name `D2DAdapter.scala` as the source of two capability bits. `tb/ucie/adapter/d2d_adapter.sv` has the ports and the name of `d2d_model`: it is what the brief calls `d2d_rtl.sv`.
