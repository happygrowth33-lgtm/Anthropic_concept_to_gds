# Hand-over: UCIe die-to-die adapter (key: adapter)

Block between the protocol layer (`hbf_link_host/dev`, FDI) and the PHY (RDI), one per die and UCIe module, 1 GHz, one 256-byte flit per cycle and direction.
Read first: `docs/notes/notes_ucie_adapter.md` (requirements, interface, rules for the PHY, numbers, open points), then `docs/design/ucie_adapter.md` (state machines, why it cannot deadlock).

## 1. What I own
| File | md5 | |
|---|---|---|
| `rtl/ucie/ucie_adapter.sv` | aec6b7e2 | the module to harden, counters |
| `rtl/ucie/ucie_adapter_pkg.sv` | d1f06573 | every constant from outside, with its origin; `[mem]` = from memory, not checked |
| `rtl/ucie/ucie_adapter_tx.sv` | d1773439 | number, header, CRC, retry window, repeat, timer, NOP flits |
| `rtl/ucie/ucie_adapter_rx.sv` | b434a51c | hand over, check, cancel, Ack/Nak |
| `rtl/ucie/ucie_adapter_lsm.sv` | 3172a28a | link states, handshakes, refusal of L1/L2, time limits |
| `rtl/ucie/ucie_adapter_sb.sv` | 1b3e5de1 | sideband messages, parity, credits |
| `rtl/ucie/ucie_adapter_wrap.sv` | cdb9b7bd | adapter + retry RAM 64 x 2,032 bits (`ram_1r1w`) |

`python tb/ucie/adapter/run.py version` must say `rtl a8f2e19f, bench 64cfccb1` (sum without comments). The seven RTL files are the same in the common set and in the layout queue.
Tests: `tb/ucie/adapter/` (runner `run.py`, planted bugs `mutate.py`, Python reference `adapter_ref.py`, behavioural PHY `rdi_model.sv`). Results: `results/ucie_adapter_*.json`; every one names the sums it was made with.
Not mine and not touched: the logical PHY (`rtl/ucie/ucie_logphy*`, `ucie_sideband*`, `tb/ucie/phy`), which the owner has put aside.

## 2. State
Finished with rtl a8f2e19f:
- Function: 45 of 45 tests, four random ones also with SEED 1, 2, 3 (`ucie_adapter_tests.json`). Speed and latency: 6 of 6 (`ucie_adapter_rate.json`): FDI to FDI = wire + 3 cycles, no gap up to 24 cycles RDI to RDI one way, 27 both ways.
- Planted bugs: 91 of 91 caught (`ucie_adapter_mutants.json`).
- Synthesis, ASAP7 typical, no wires: 783.4 ps = 1,277 MHz at 1,000 ps, 7,871 um2, 9,183 flip-flops (`ucie_adapter_synth.json`). With 650 ps taken by the band at every RDI pin the worst pin still has 153 ps.
- Formal (`formal/`, key formal): numbering, window, repeat, timer and the two output places of sender and receiver hold for all times, also at the real size. NOT covered: arithmetic of the CRC, link states, sideband.
- Tests of `tb/link` over two adapters: 33 of 33 (21:44), with the link as it was at 18:53 UTC, that is before its start was repaired (`rtl/link/hbf_link_rx.sv` 37ed890f). They did not show that fault.

Stopped at 22:24 UTC for the wrap-up: the tests of `tb/link` once more, with the repaired link and the newest bench; 272 of 500 C++ files were compiled, no test had run. So nobody has a result of
the adapters with the repaired link in `tb/link`; the formal and function results do not depend on the link.
Plain UCIe flits (`NUM_IN_CRC=0`), last RTL, 22:41: 2 of 2; wrong data in 20 of 20 runs with lost and 20 of 20 with doubled flits, as expected (`ucie_adapter_plain_NUM10.json`).
Older RTL, not repeated: `link_bw` 12 of 12 (219.4 GB/s read at four AXI ports, target 192; made 25 December 03:23, the row carries no check sum of the RTL).
Speed (`rate`) against the RTL of 17:08 (ae6cc5b8): same latency and same gaps, but at one broken flit in 30 the last RTL is slower: 0.37 / 0.40 instead of 0.42 / 0.44 flits per cycle, 45.6 instead of 38.7 cycles per repeat.
At 1 in 100 and rarer the difference is below 1 %. Cause NOT examined: other random numbers (circuits and bench both changed in between), or a real difference. Known changes: 11 lines of the sender at 17:45 for the layout (rtl 5597a80e before it); what differs between ae6cc5b8 and 5597a80e I did not record. The proof that old and new sender are equal (key formal, `adapter_eq`) is not finished: 3 cycles, induction timed out.

NOT proven, NOT done:
- Header fields, kinds, CRC polynomial and bit order, two capability bits, all time limits in ms come from memory of the UCIe text. Two of our adapters always agree; a foreign one was never tried.
- Refusal of L1/L2 (PMNAK after 1 us): message codes from the open Berkeley code, not from the UCIe text. 1 us also during a Retrain is our own choice. LinkReset and Disable asked for over the sideband get no answer.
- The PHY below is a model. The last run with the RTL of the logical PHY was at 02:36 UTC, with older versions of both.
- No scan, no layout by me (key host has `ucie_adapter_wrap`), retry RAM only as an assumed 0.043 um2 per bit.
- Own extension: the flit number is inside the CRC, because plain UCIe flits hand over wrong data when a flit vanishes before an Ack flit (20 of 20 runs). `NUM_IN_CRC=0` turns it off.

## 3. Next steps in order
Verilator 5.054 and cocotb in the path, `BUILD_ROOT=<folder> JOBS=<processors>` set. Times are real time on the 4-core machine at load 45 to 50, on a free processor expect a third or less.
1. In the common set: `python tb/ucie/adapter/run.py link`: needs `third_party/tt-oca-harness-aou`; about 500 C++ files (30 to 60 min here; ten processor minutes, says `tb/link/run.py`) and 20 min of tests. Do it twice: with the `d2d_adapter.sv` of the common set (ignores the two new inputs `cfg_late` and `cfg_fill` of the model), then with
   `flow/ucie_adapter/d2d_adapter_next.sv` in its place: there side `cfg_late` really comes up later and empty flits fill the idle cycles, which is the case in which the old link could stay dead. It is lint clean and has never run.
   Passed: last line `failed: none`, `link_func` in `results/ucie_adapter_tests.json` with rtl a8f2e19f.
2. `python tb/ucie/adapter/run.py link bw` (15 min after step 1), then `SEED=<n> RESULTS=<other folder> ... run.py rate` with n = 1, 2, 3 on this RTL and on the sender of before 17:45 (`flow/ucie_adapter/before_1745/`, all other files are the same) to settle the value at 1 in 30 (never tried with SEED; without RESULTS it overwrites `ucie_adapter_rate.json`). Passed: 12 of 12; reads at least 192 GB/s in `ucie_adapter_link_bandwidth.json`.
3. If any RTL file changes: `run.py func` (5 min build, 12 min of tests), `SEED=1 REUSE=1 TESTCASE=retrain_any_time,retrain_and_losses,late_answer,sideband_losses run.py func` (also 2, 3), `run.py rate` (2 min), `mutate.py` (55 min in all), then
   `CPUS=1 FILES="<pkg tx rx sb lsm adapter>" flow/run_orfs.sh ucie_adapter asap7 1000 60 synth` and `flow/synth_sta.sh ucie_adapter asap7 1000` (2 processor minutes, 300 MB; 40 min here), and the proofs of `formal/`.
4. Netlist of the layout run through the function tests: key host does it (`gate_test.py` on `ucie_adapter_wrap`, running at 21:00).
5. Round two (`docs/design/round2.md`): point 17, let the clock of the sender's data registers stand when no flit comes (`pl_trdy` falls after 64 idle cycles, returns one cycle after `lp_valid`; saves about half of 4.4 mW per adapter at rest);
   point 14, UCIe link capability register in `hbf_sbreg` (six lines, value 0x0000_8454 at offset 0x0C; the order of bits [15:11] must be checked first).
6. Compare everything marked `[mem]` in `ucie_adapter_pkg.sv` with the UCIe specification. All of it is in that one file.

## 4. Traps
- `run.py` stamps a result with the sums at the END of the run: do not edit files in `rtl/ucie` or `tb/ucie/adapter` while a run is going on. `REUSE=1` refuses a build made from other sources.
- `run.py link` works in `$BUILD_ROOT/link_src` and overwrites it: never two link runs with the same `BUILD_ROOT`.
- A new port of `tb/link/d2d_model.sv` has to be added to `tb/ucie/adapter/d2d_adapter.sv` too (same module name, takes its place), with a default value.
- Registers hold random contents before the first reset (`+verilator+rand+reset+2`): a netlist or another build with other names gives other random numbers and up to 100 other cycles in bring-up. With `rand+reset+0` RTL and netlist agree to the cycle.
- A planted bug that gets through means a gap in the tests, not in the list. The last one: a test took the answer to one wish for that to another; to the cycle is the only safe check.
- One of 65,536 patterns that hit all lanes at once passes a CRC. The PHY model draws such damage once more and logs `UNSEEN`; before that a random test (SEED=4) failed once although the design was right.
- `r_pl_state_sts` and the other slow RDI inputs go into a register first; only `tx_en` and `link_up` take the state directly. Do not make that shorter: the layout needs it, and the tests count on LinkError after 2 cycles.
- The header stage loads with `pl_trdy`, not with `take`: 2,048 flip-flops hang on it and `lp_valid` comes late from the link. Assertion `a_free` guards it.
- Synthesis under load gets almost no processor: raise the share of the own container (`docker update --cpu-shares 16384`). Mapping noise is about 5 % (783 to 825 ps for the same logic).
- A sideband packet's length follows its received opcode, so a damaged header leaves data behind that read like a message; `_sb` believes nothing until the borders are certain again. A PHY that drops damaged packets must drop the 64 bits behind the header as well.

FINAL 23:00 UTC
