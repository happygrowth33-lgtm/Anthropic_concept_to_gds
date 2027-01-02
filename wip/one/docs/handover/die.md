# Hand-over: die level of the flash base die (key `die`), 25 December 2026, 22:50 UTC

What it is: always-on registers, resets and power-up, registers and interrupt over the UCIe sideband, the strip of one channel with all its clock crossings, and the top with 16 channels.
The design itself is described in `docs/notes/notes_hbf_die.md` (interface, how it is built, what the compute die has to do, limits, list of waits); this page says only where the work stands.

## 1. What I own
Circuits, all identical to the common set (`merge/repo`), md5: `hbf_aon` ae2c70f9, `hbf_rst` 174cc16e, `hbf_base_die` 68597c01, `hbf_base_die_ch` 561fb0ad (merged with the layout of the strip), `hbf_base_die_fdi` 5d62f96e,
`hbf_sbreg` f4a445ae, `hbf_sbreg_host` 25b019a3, `hbf_sbreg_mux` 098476e4, `hbf_sbreg_pkg` b3339e8c, `hbf_sync` 06b9618d, `hbf_sync_bus` 5958db17, `hbf_sync_iso` 910e0a4c, `hbf_sync_req` 705439bc, `hbf_sync_rst` 0a6615a0.
No circuit of this part is waiting for a change. Bench: everything in `tb/hbf_die` (final form in the block at the end, 18 of 29 files are newer than in the common set). Results: `results/hbf_die_*.json`.

## 2. State
Bench kinds of `python tb/hbf_die/run.py <kind> PARAM=value ...`; "row" = entry in `results/hbf_die_tests.json` with a digest of the sources it was made from; `run.py check` says which rows fit the present files.
| Kind | State on the merged circuits |
|---|---|
| `rst NCH=3`, `review`, `parts` | finished, 9 (seeds 1, 2), 2 and 3 tests passed, rows valid |
| `func NCH=3` | 23 of 23 passed at 1,000, 500 and 250 MHz; `tb_die.sv` has changed since (first clock edge, no effect on the circuits), so the three rows have to be made once more |
| `stack NCH=2` (real link and adapter at both ends, stand-in for the flash side) | 5 of 5 passed at 19:14 with the OLD `hbf_link_rx.sv`; to be repeated with the new one |
| `stack NCH=2`, `test_link_start` (new; open link core at the compute die) | seeds 1 to 4 passed on the repaired files: 256 starts (reset types 01, 10 and power-up, every start with another clock, registers read all the time), none dead; the first flit came before the own Active in 74 starts at the base die and in 181 at the other end. **The same test with the old line in `hbf_link_rx.sv` fails at the very first power-up** (seed 1; the first flit came 3 cycles before the own Active in both channels) |
| `npu NCH=2` (new kind: the compute die's own end `npu_host` against ours) | `test_link_start` seeds 1 to 16 passed: 1,024 starts, none dead, first flit before the own Active in 355 (base die) and 668 (compute die). With the old line in `npu_host_rx.sv` it passes as well (64 starts): our end sends a flit only when there is something in it, so that old line was harmless against this base die; it hangs against an end that sends empty flits (shown by the tests in `tb/link`). 26 December: the four other tests and `test_stack` passed as well, seeds 1 to 4. Through one port this end writes 15.9 GB/s of whole pages and 12.8 GB/s of single beats, through four 63.2: it brings 128 bits per cycle and port, one word for the address and four for a beat. The limit of 14 GB/s in `test_link_rate` was that of the open core and now takes the smaller of both |
| `npu NCH=16`, `test_stack` | Passed on 26 December, seed 1: 16 channels at once with the real link ends of both dies read 3,509.9 GB/s of whole pages, lowest channel 215.6; 13 channels while 3 are reset 2,846.3 GB/s. The flash channels are the stand-in and faster than the link: this is what the link carries |
| `stack NCH=16` | Passed on the final files, 25 December 23:26 (`results/hbf_die_stack.json`, sources b25e294d): 16 channels at once read 3,509.3 GB/s of whole pages, lowest channel 215.6, 219.4 GB/s per channel at 1 GHz; 13 channels while 3 are reset 2,846.5 GB/s; no dead link. With the old `hbf_link_rx.sv` one link stayed dead after a reset (fault below) |
| `real NCH=1` (complete flash channel, stand-in for the link) | 4 tests passed on 25 Dec 14:57 on files from before the merge; all 6 passed at the layout engineer of the die on the set of 19:10; no valid row for the final set |
| `whole NCH=2` (everything real except PHY and flash dies), sizes as in step 5 | Built and run for the first time on 26 December, passed: `test_whole` seeds 1 to 3 (one channel reset with type 00, 01 and 10 while the other works), `test_whole_severe` seed 1, and of `test_die_real` `test_real_link_counters` and `test_real_always_on`. `test_real_start` and `test_real_heat` passed as well, `test_real_resets` and `test_real_marks` were cut off by a restart of the machine. Before the repair of the bench `test_whole` and `test_whole_severe` stopped with "command to a busy plane", see the traps |
| `whole NCH=16`, `test_whole`, sizes as in step 5, flash times 150, 500 and 800 cycles (read, program, erase) in place of 300, 3,000 and 5,000 | Passed on 26 December, seed 1: all 16 real channels start together, READY 140,900 ns after the links. 13,590 pages (55.7 MB) written, 47.3 MB read back and compared, nothing wrong; three channels reset with type 00, 01 and 10 while 13 write and read on. 252,460 ns. No stored row, because the times were changed |
| planted bugs (`tb/hbf_die/mutate.py`, 90) | not run on the merged set; 18 of 18 planted crossing holes and the earlier list of bugs were found before the merge |
| crossings (`tb/hbf_die/cdc.py`) | finished on the merged set, 22:40: 4,121 flip-flops, 289 kinds of crossings, none without a method; 21 of 21 planted holes found (two of them only after a repair of the checker: one exception was too wide, one planted change was no hole) |
| the design as the synthesis reads it (`AS_READ=1 ... func NCH=3`) | never run on the merged set |
| synthesis (`tb/hbf_die/synth.py`, 1,000 ps, no wires) | finished: `hbf_aon` 911 um2, 604 ps; `hbf_rst` 744 um2, 3,171 ps (a reset net to a port, clock 5,000 ps); `hbf_sbreg` 1,107 um2, 454 ps; `hbf_sbreg_host` 969 um2, 560 ps; `hbf_base_die_fdi` 12 um2, 502 ps; no RAM bits. The strip `hbf_base_die_ch`: only from the layout |

**The fault of the evening (found by `stack NCH=16`, repaired 21:27):** after a reset of a link about one start in 120 never came up, without any error. The receiver's `pending` was set by every flit, also by an empty one; the other end sends an empty flit
in every cycle until the link is enabled; if the first of them arrived before the own FDI was Active, the own ActivateReq was held back for ever. Repaired at both ends: `rtl/link/hbf_link_rx.sv` 37ed890f, `rtl/link/npu_host_rx.sv` d3bf79f7.

**Not proven:** the complete die (`whole`) at full size (PL_LG 7 and BLK_LG 10 in place of 4 and 4) and with the compute die's own end of the link; anything with a real PHY (it is a model: 8 cycles each way for flits, 120 for a sideband word, both assumed); the layout of the sideband packets against the UCIe
specification itself; whole pages at 500 and 250 MHz over the real link (at least 96 and 48 GB/s wanted).

## 3. Next steps, in this order
Before: `export PATH=<eda>/bin:$PATH` (Verilator 5.054, cocotb 2.1.0, yosys with slang), `BUILD_ROOT=<folder with 2 GB>`, `RESULTS=<repository>/results`, `CCACHE_DIR=<folder>`. A run has passed when its last line says "failed: none" and the return code is 0.
Times were measured on 4 cores with a load of 45: with free cores expect a third or less. One simulation is one thread and needs about 60 MB; memory of the compiler steps was not measured (under 1.5 GB each).
1. `TESTCASE=test_stack python tb/hbf_die/run.py stack NCH=16` **first of all**: the headline of the stack rests on it and it has no valid row. Build about 10 min, 6 min of simulation, 58 MB. Wanted: at least 191 GB/s per channel, 3,072 GB/s together,
   and the part "after the resets" through (there one of 16 links stayed dead before the repair); row in `results/hbf_die_stack.json` with `"test": "passed"`.
2. `TESTCASE=test_link_start SEED=5-16 python tb/hbf_die/run.py stack NCH=2`: 120 s of processor time per seed (64 starts), build 140 s. Passed: `results/hbf_die_starts.json` has 16 seeds. SEED=1-16 with `npu NCH=2` costs 15 s per seed.
3. After any change of the receivers: the same test with the old file must fail, `SWAP=hbf_link_rx=<old file> TESTCASE=test_link_start python tb/hbf_die/run.py stack NCH=2` (old files, and a log of the failing start with the states of both ends:
   `work/hbf_die/hunt`). Expected: "not within 60000 ns: link of channel 0". It is also planted bug 89 of `mutate.py`; bug 90 (`npu_host_rx.sv`, kind `npu`) will be found by the assertion `a_start` only, not by a dead link, see the table.
4. All tests of `stack NCH=2` (no TESTCASE), REUSE=1 after the build of 2: 15 min here. `npu NCH=2`: done on 26 December.
5. `python tb/hbf_die/run.py whole NCH=2 PL_LG=4 BLK_LG=4 LB_W=2 SPARES=2 AREA_LG=10 BOOT_LIMIT=200000 STAGES=4`, before that the same with `BUILD_ONLY=1`, then `REUSE=1 MODULE=test_die_real TESTCASE=test_real_link_counters,test_real_always_on`. Done on 26 December. Still to do: `REUSE=1 MODULE=test_die_real TESTCASE=test_real_resets,test_real_marks`. Processor time: build 10 min and 750 MB, then 1 s for 600 ns with two channels: 6 to 9 min for each test. With 16 channels 1 s for 67 ns: `test_whole` takes 63 min and 150 MB. For that run `SWAP=dies_real=<file>` gave a copy of `dies_real.sv` with the shorter flash times; they save little at the start, which reads its pages in small pieces.
   Only when `rtl/hbf`, `rtl/link` and `rtl/ucie` do not change any more. NCH=1 cannot be built (see traps).
6. `real NCH=2` with the same sizes (6 tests; one channel cannot be built, see traps), `func NCH=3` at three clocks (`LCLK=500`, `LCLK=250`, none; 20 min each here), then `test_link_bucr`, `test_link_error` with seeds 2 to 4 and with LCLK=500 and 250.
7. `python tb/hbf_die/mutate.py` (6 builds, then some 100 short runs, 2 to 4 hours here), expected 90 of 90: a bug that is not found means a better test, not a shorter list.
8. `AS_READ=1 python tb/hbf_die/run.py func NCH=3` (needs docker or another yosys with slang), `python tb/hbf_die/run.py lint` and `check`.
Round two (agreed): a counter in `hbf_link_cfg` S_POLL that reports an error when the link is Active and never enabled; FILTER = 22 instead of 21 in `hbf_rst` (margin for the 100 ns of the reset pins); a plane that falls silent while the channel works never answers its reads.

## 4. Traps
- Verilator 5.054 loops for ever in its constant folder at `hbf_aon.sv` line 150 with NCH = 1 and eats 7 GB: build `stack`, `npu`, `real`, `whole` with two channels or more.
- A block that Verilator compiles on its own (`hier_block`) hands its clock on together with its new data and not before them. Registers behind it that use this clock take every value a cycle too early. `hbf_die_chain` behind
  `hbf_base_die_ch` is the only such place (`whole` with STAGES > 0): commands came twice or not at all. `dies_real.sv` gives these registers the clock of the strip directly, and `passed_clock` sees that it is the same one.
- `run.py` rows are keyed by a digest of the sources without comments and of the tests; a changed test file invalidates its rows. `MODULE`, `PLUS`, `WAY_PS` and `SWAP` runs are never kept.
- Use the python of the eda folder; the system's has no cocotb. `REUSE=1` runs the old build without looking whether a source is newer.
- `LCLK=250`: time limits counted in link clocks become four times longer; `until()` in the tests already multiplies by SLOW, own waits have to as well.
- An answer to a reset command over the main band needs up to 125 link clocks at 250 MHz with the real link: if it is cut off, build with T_ANSWER=400 (the value of the design; the bench uses 100).
- A link that hangs shows no error anywhere: read always-on register 0x300 (state) and 0x318/0x31C (flits out/in); counting flits with "ready 0" is the picture of the fault above.
- Host reads over the sideband during the start delay the adapters' own messages and make rare orders frequent: keep them in every test of the start.
- The two adapter ends must not be reset together: the base die goes first, the compute die waits until its own link leaves Active, otherwise the start ends in LinkError and only reset type 01 or 10 helps.
- Several seeds of the bench stopped at 56 ns with a false alarm of the first clock half: repaired in the `tb_die.sv` listed below, not in older copies.

FINAL 22:50 UTC
