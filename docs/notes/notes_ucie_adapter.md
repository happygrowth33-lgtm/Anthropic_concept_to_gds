> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Notes: die-to-die adapter of one UCIe-A x64 module (`rtl/ucie/ucie_adapter*.sv`)

State: RTL, tests and 7 nm synthesis are done; what was not repeated with the last RTL is marked (*). One adapter per die and module, 1 GHz, 256 bytes per cycle and direction, between `hbf_link_core` (FDI) and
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
| 9 | 1,000 ps in 7 nm, aim 1.15 GHz after synthesis without wires; no combinational path from input to output | ucie.md, Targets; common.md rule 3 | met: 783.4 ps |
| 10 | Reference in Python, the tests of `tb/link` over two adapters, planted bugs | ucie.md, Tests; common.md rule 4 | met: planted bugs: 91 of 91 caught by the tests named for them |
| 11 | Reset of PHY and adapter of the base die alone (register BUCR, type 00) must not lose data silently | HBF 5.9.2.5 l. 3117-3119; own reading | met: LinkError, cause 6 |
| 12 | Link power management (L1, L2) | HBF 5.1.1.2 l. 999-1000; errata 16:25, point 2 | no power states; a partner that asks for them is refused (PMNAK after 1 us), our link stays Active and no flit waits |
| 13 | Register access over the sideband, mailbox, link capability register | HBF 5.8 l. 2596-2598, 2607-2610; 5.1.1.3 l. 1010-1012 | not in the adapter; `hbf_sbreg` of the die level, what it needs for the capability register: section 9 |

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
**Wishes we refuse:** Req.L1 and Req.L2 of the partner's adapter get Rsp.PMNAK 1,000 cycles later (1 to 2 us are allowed), a link test with parity its Nak at once; no state changes and no flit waits, also in a repeat or a Retrain.
**CRC of the payload** is calculated once and kept with the flit; header and number are added when it is sent (the CRC is linear). So the receiver finds a bit that flips in the retry RAM.
**No deadlock:** the receiver never waits; an acknowledgement needs no buffer and no credit; a repeat never waits for new flits; time without progress is bounded ((4 + 1) x 375 cycles, then
Retrain, then LinkError); every sideband request is repeated and every one answered. States and the full argument: `$S/work_ucie_a/design.md`.

## 3. Interface
FDI: names of `hbf_link_core`. RDI: table of the brief with prefix `r_`. RAM: `ram_we/waddr/wdata`, `ram_re/raddr`, `ram_rdata` one cycle after `ram_re`, kept until the next read. `rst_n` is
asynchronous; its release has to be synchronous to `clk` outside. Software: `err_cause` (1 PHY, 2 protocol layer, 3 capabilities, 4 no answer, 5 repeats and Retrain in vain, 6 partner alone reset),
`num_mode`, ten 48-bit counters `n_*`.
**Three rules for the PHY.** (1) After a Retrain it shows Active only when all sideband messages of both directions from before have been delivered (sideband empty), at least 8 cycles after their last word (3 are enough for the adapter alone; the multiplexer in front of it hands on whole packets only. Corrected on 26 December). A PHY that arranges the return to Active with messages of its own on the same sideband does
so anyway. If it is broken: flits sent too early are repeated; if a request is lost at the same moment, LinkError with cause 4 after `SB_LIMIT`. (2) It
cuts sideband packets by the received opcode (HBF table 14) and hands over damaged ones, too. One that drops them itself has to drop the 64 bits behind a damaged header as well. (3) We ask only for Active and Retrain: a wish of the
other PHY for L1 or L2 it refuses by itself, and a Retrain that fails ends in LinkError. LinkError, LinkReset, Disabled and `pl_trainerror` at the RDI end the link at once, Active.PMNAK is Active, any other state counts as a Retrain, but only for `SB_LIMIT` cycles (8 ms), then LinkError with cause 1.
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
| Function | 45 of 45 tests pass; `retrain_any_time`, `retrain_and_losses`, `late_answer`, `sideband_losses` also with SEED=1, 2, 3 | `run.py func`; `ucie_adapter_tests.json` |
| Tests of `tb/link` over two adapters | 33 of 33 with the link as it was before the repair of its start (`hbf_link_rx.sv` 37ed890f, 21:29); with the repaired one not run yet; bandwidth test 12 of 12 (*) | `LINK_FROM=<repository with the newest tb/link> run.py link`, `... link bw`; same file |
| Read data at the four AXI ports, 64-beat bursts (*) | **219.4 GB/s** (3 ports 192.0; 10 % writes: 219.4 + 23.4) with 11 cycles FDI to FDI; 212.8 at 30, 159.7 at 40 | `ucie_adapter_link_bandwidth.json` |
| The same with one flit in 1,000 / 200 lost (*) | 210.0 / 181.0 GB/s | same |
| One flit per cycle and direction | no gap up to D = 24 one way, D = 27 both ways with 64 places; formula of section 3 holds for all 25 latencies | `run.py rate`; `ucie_adapter_rate.json` |
| Latency FDI to FDI | D + 3: 4 / 11 / 23 cycles at D = 1 / 8 / 20 | same |
| NOP flits | none with traffic both ways; 0.125 per cycle on the empty return direction | same |
| One broken flit | 27.5 cycles of bandwidth at D = 8; that flit takes 39 instead of 11 cycles, 26 flits are repeated; a lost last flit waits for the timer, 422 cycles | same |
| Broken flits 1/1,000, 1/100, 1/30 | 0.97, 0.76, 0.39 flits per cycle | same |
| Bit error rate 1e-15 (**calculated**) | 2.05e-12 of the flits broken, one repeat in 488 s per direction, 5.6e-11 of the bandwidth | same |
| Reset to Active; Retrain | 1,025 and 554 cycles with 120 cycles of sideband latency; dead line: Retrain after 1,889, LinkError after 4,051 cycles | same |
| Flits lost or doubled with plain UCIe flits (`NUM_IN_CRC=0`) | wrong data without cancel in 20 of 20 runs with 47 lost and 20 of 20 with 44 doubled flits; with the number in the CRC none | `run.py plain NUM1=0`; `ucie_adapter_plain_NUM10.json` |
| Planted bugs | 91 of 91 caught by the tests named for them; the first runs had missed 9, see below | `python tb/ucie/adapter/mutate.py`; `ucie_adapter_mutants.json` |
| With the RTL of the logical PHY (02:36, before it was put aside; both in the version of that hour) | 7 of 7 tests down to the lanes, 13 to 15 cycles FDI to FDI | `run.py phy`; `ucie_adapter_phy.json` |
(*) made with an older RTL, before the last small changes: 09:50 an old answer after a Retrain; 12:30 number 0, vendor message, damaged headers; 13:55 a Nak at the time-out; 15:00 garbled capabilities; 16:40 L1 and L2 refused; 17:45 sender and receiver of the layout, meant to be equal at the pins, proof of that not finished.

How it is tested: a scoreboard compares all 250 bytes of every flit at the FDIs; the Python reference (`adapter_ref.py`, written from the design note, CRC once more bit by bit) reads every flit at both RDIs and predicts
flit by flit what the receivers show and cancel, also across a Retrain; assertions check FDI and RDI (`link_rules.sv`, with all rules of `d2d_model.sv`); registers start with random contents. Tests: every single bit of a flit,
bursts, lanes, lost and doubled flits, framing errors, errors in acknowledgements, Naks and repeats, acknowledgements of other flits with a CRC that fits, a dead direction, a stuck lane, wrong bits in the retry RAM, single flits at
every distance, Retrain and LinkError at any moment, lost and foreign sideband packets, each bit of each sideband message, a protocol layer that answers late, resets of both dies and of one.
**Faults that my tests had passed at first**, who found them, and what has changed. For every one a test and planted bugs were added; the reference model had two of the gaps itself (flits that come too early after a Retrain, the number 0).
| Found by | Fault | Now |
|---|---|---|
| Planted bugs, first runs: 9 missed | six gaps in the tests (a protocol layer that answers at once; no lone flit; no false acknowledgement; no prediction across a Retrain; no repeat that loses its own end; the exact cycle from which a wish for L1 gets an answer of its own), two conditions in the RTL that were never needed, one bug planted without effect. Behind them one fault: a repeat started by the timer began twice, `n_replays` counted it double | gaps closed, conditions removed, a repeat begins one cycle earlier; `last_flits` |
| Review of the base die (`review/die/reviews/2026-12-25_die.md`, 6 and 9) | a `Rsp.Active` from before a Retrain counted as the answer to the next request: one side began too early, and if its new request got lost, the other waited for ever | ignored while the RDI is down, the wait has a limit; `old_answer`, `retrain_and_losses`, the reviewer's own tests in `test_review_adapter.py` |
| Outside review of the repository (section 3; answers in `$S/pr1/answers/adapter.json`) | 3.1: an Ack of the number 0 released flits that had not arrived. 3.6: one lost vendor message left a direction without numbers for good. 3.2: data behind a damaged header could be read as a message (the double credit they saw does not exist: a bit flips before the PHY cuts the packets, not behind it) | `number_zero`, `vendor_message_lost`, `sideband_bits`, `data_as_message`; the old states of 3.1, 3.3 and 3.7 also fail with all assertions off |
| Formal proof (`$S/formal`, another engineer; sender and receiver of one end) | a Nak in the last cycle before the time-out: two repeats began in a row, `n_replays` counted both; no flit was wrong or lost | `nak_at_the_time_out`. On today's sender and receiver now proven for all times, also at the real size (64 places, time-out 375; `formal.json`, 19:15): one repeat for each reason and for each time-out, window of the acknowledgements over the wrap 255 -> 1, order of the numbers after a repeat, each payload under its number, the two places at the pins, `a_free`. Not covered: arithmetic of the CRC, link management, sideband |
| Other random numbers (SEED=2) | garbled capabilities whose one parity bit fitted by chance ended the bring-up with LinkError | asked for once more; `garbled_capabilities` |
| Requirement trace (`$S/req/C_checked.json`) | a wish of the partner for L1 or L2 was passed over, so it would have given the link up after its 8 ms; an RDI that itself shows L1 or L2 left us in Retrain without end | refused; time limit; `power_states`, `other_wishes`, `phy_states` |

**Three places are now as the host side's layout engineer wrote them**, equal to mine at every pin in every cycle (their proofs, `$S/build/lay_host/eq_tx`, `eq_rx`, `eq_head`), because `lp_valid`, `r_pl_valid` and `r_pl_trdy` come late and each switched 2,048 registers: the header stage loads with `pl_trdy`, which is 1 only if the stage is free (`a_free`); the receiver's data register loads whenever the receiver is open; the output has two places in turn.
**As the synthesis reads it:** 17 of the 45 function tests, chosen from all groups, pass when the adapter as slang and Yosys have read it, written out as gates, stands in place of the RTL (`$S/work_ucie_a/asread/run.sh`), and six of them, 640,000 cycles with random damage and Retrains, end in both in the same cycle when all registers start at zero (`steps/run0.sh`): simulation and synthesis understand the source alike. (State of 17:21; the one change since then, 17:45, was proven equal with the same front end: `eq_head`.)

## 5. What the CRC sees (calculated exactly with the reference, test `crc_strength`)
Always found: 1, 2 or 3 wrong bits in a half; everything one lane does during a flit, so a stuck lane never gets through; any pattern on 8 neighbouring lanes in one unit interval.
Not always: all 64 lanes hit in one interval 2^-16; bursts up to 16 bits in bit order except one pattern in 12 positions each, where the burst runs into the CRC bytes. The number takes 8 of the 32 check bits:
a flit is accepted only with the one number that is wanted, so for that decision all 32 bits count.
The tests met this limit once: with SEED=4 `retrain_any_time` handed over a wrong flit, 102 wrong bits in three unit intervals of one half, and the reference found its CRC right, too. No receiver can tell such a flit. So the PHY model now draws damage that
no CRC can show once more and logs it (`UNSEEN`; not once in the function tests of today with all seeds), and every wrong flit in a test is a fault of the design.

## 6. Synthesis, ASAP7 typical, 1,000 ps, no wires, no layout (`$S/work_ucie_a/synth.sh 1000`: `flow/run_orfs.sh ucie_adapter asap7 1000 60 synth`, `flow/synth_sta.sh`)
**Slowest path 783.4 ps = 1,277 MHz; 7,871 um2**; 58,081 cells, of these 9,183 flip-flops (35 % of the area) and 13,342 XOR/XNOR for the CRCs (`ucie_adapter_synth.json`).
Versions with nearly the same logic gave 783.4, 783.6 and 824.9 ps: about 5 % is noise of the mapping. Path: `u_rx.pl_data[8]` -> `u_rx.last[0]` (received flit, CRC of one half, comparison with the number that is wanted, number stepped on).
Retry RAM (not synthesised): 130,048 bits x 0.043 um2 per bit (assumption of the project, a lower bound for a RAM that is 64 words deep and 2,032 bits wide) = 5,592 um2; made of flip-flops it would be 38,000 um2 and more.
Sixteen adapters: 0.126 mm2 of logic + 0.089 mm2 of RAM on each of the two dies. For one module this is a strip 34.6 um deep along its 388.8 um edge, 3 % of the depth of its bump field (about 1.06 mm, `facts_bumpmap.md`).
With 650 of the 1,000 ps for the band, the wires and the PHY at every pin of the RDI (350 ps are ours) all paths fit on this netlist without wires: tightest inputs `r_pl_cfg_vld` +159, `r_pl_data*` +170, `r_pl_cfg_crd` +203 ps, tightest output `r_lp_data*` +153 ps (`$S/work_ucie_a/rdi/run.sh`).
Layout of `ucie_adapter_wrap`: engineer of the host side. After the clock tree of their run with the final files (950 ps, typical, wires estimated, `docs/design/layout_news.md` 19:36) all pins of the RDI hold their 350 ps with 12 ps and more to spare, `r_pl_state_sts` +61 ps; `lp_valid` and `lp_irdy` have to be there 287 ps before the clock edge, 760 ps before the last change.

## 7. From memory of the UCIe specification, not checked against the document (all in `ucie_adapter_pkg.sv`, marked [mem])
Places of number, kind and stack in the header; codes explicit 00, Ack 01, Nak 10; numbers 1..255, at most 127 unacknowledged; implied number of Ack flits; CRC x^16+x^15+x^2+1, start 0, not inverted, bit and byte
order; capability bits retry (5) and format 6 (27). From the Berkeley code: sideband packets, parity, message codes, the refusal of L1 and L2 with its 1 to 2 us, capability bits streaming (4) and stack 0 (7). From the AXI-over-UCIe core: positions of header and CRC bytes, protocol
identifiers. A foreign adapter will not work with ours before these are checked; two of ours always agree.

## 8. Assumptions
Both dies carry this adapter. The PHY delivers flits in order, whole sideband packets, and returns no more credits than it got; it resets its sideband together with the adapter. One clock per die, 1 GHz, same average
frequency on both sides (the PHY bridges the phase). The PHY keeps the rule of section 3 for the return from a Retrain. 1, 4 and 8 ms for the sideband are ours, after the 8 ms that UCIe allows for a state (from memory).

## 9. For the die level
- `hbf_sbreg` between adapter and PHY: the adapter sends four packets at bring-up, two per Retrain and one per refused wish (opcodes 10010b with 2 words, 11011b with 4; dstid 101b), more only if some get lost. All other packet types of HBF table 14
  may reach it: it passes over them and returns their credit (test `foreign_packets`); it uses only those two opcodes with dstid x01b, right parity and its own codes. Data of a packet are always two words.
- **Rules for the PHY (section 3) and for its models:** the newest `tb/hbf_die/phy_model.sv` (15:27, by the die engineer) keeps rules 1 and 2; older copies return to Active after a fixed time and flip sideband bits behind the cut.
  `hbf_sbreg_mux` has the same rule against data behind a damaged header (the adapter cannot do it for it, because it does not see the damaged header of a register request). On the way out `hbf_sbreg`
  keeps the order. On the way in a message for the adapter can wait in it behind register requests until those before are served (normally tens of cycles; if the channel does not answer, up to `CSR_LIMIT` = 65,536 each): then an old answer can still come late. That costs repeated flits, nothing is lost (test `late_answer`).
- LinkError is final: adapter, protocol layer and the other die need a reset. A reset of one die alone ends in LinkError on the other (`err_cause` 6), which tells the fresh one: reset both; it is event code 12 of the die level (`hbf_base_die_ch.sv`). `shutdown` can drive `lp_linkerror`.
- The reset of the adapter needs no clock, only its release does: a PHY that stops `clk` during a reset is no problem for this block. The counters `n_*` run on and wrap; they are registers in `clk`, for other clocks take a snapshot.
- **Link capability register** (HBF 5.1.1.3 l. 1010-1012): the adapter has no registers and passes over register requests; `hbf_sbreg` answers them, today only in address space 0xF. On the list of round two (14), about 6 lines there: a configuration read with address [23:12] = 0 gives
  0x0000_8454 at offset 0x0C, "unsupported request" elsewhere. Bit 15 = format 6 for streaming (order of bits [15:11] from memory), bit 10 advanced package, [7:4] = 5: 32 GT/s, [3:1] = 2: x64 (Berkeley `UcieLinkDvsecRegs.scala`, `SidebandMailboxController.scala`).

## 10. Open points
- No L1/L2, LinkReset, Disable, runtime link test, second stack, register access or mailbox. A partner that asks for LinkReset or Disable over the sideband gets no answer and ends the link after its own 8 ms. The vendor-defined message carries no vendor number.
- The bandwidth falls with more than 27 to 30 cycles FDI to FDI: then `RETRY_LG=7` (127 places, D = 55 one way).
- When the link stops or ends, a flit that waits for `r_pl_trdy` is withdrawn. UCIe's text on that was not at hand.
- Timing is without wires and clock tree; 2,048-bit buses along the module edge need a layout. No scan. The link tests run with the PHY model; nothing was measured on silicon or with a foreign adapter.
- Power at rest: since the last changes for the layout the data registers of sender and receiver (4,048 flip-flops) load in every cycle, also when no flit comes. Calculated from the library (`rest/rest.tcl`): 1.1 uW each at 1 GHz with still data = 4.4 mW per adapter without clock tree, 71 mW for
  sixteen. For the sender `pl_trdy` could go to sleep after 64 cycles without a flit; the first flit after a pause would take 2 cycles more; that saves half of it. Not built, on the list of round two (`docs/design/round2.md`, 17).

## 11. Wishes elsewhere
None are needed for this block. Copies of the adapter elsewhere are older if `run.py version` there does not say rtl a8f2e19f. `third_party/ucb-ucie/README` could name `D2DAdapter.scala` as the source of two capability bits. `tb/ucie/adapter/d2d_adapter.sv` has the ports and the name of `d2d_model`: it is what the brief calls `d2d_rtl.sv`.
