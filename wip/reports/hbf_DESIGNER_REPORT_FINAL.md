HBF side, processor and DMA of the base die: designer's report, 26 Dec 2026, 15:08 UTC

Paths: H = $S/dbg/soc/hbf (work copy), W = $S/dbg/soc/work_hbf (patches, logs). "Checker" = bench and run by the checker of this block; I read those logs myself. ISS = instruction-set model of the core, its cycles are estimates.

## 1. Summary
1. **Recommendation: the base die gets one small processor per stack and no copy engine (DMA) of its own.** The processor exists as RTL with ROM, firmware and tests. It is NOT in the die yet: the connection is a patch that waits for the owner's yes. Nothing of it has a layout.
2. **Why no copy engine.** The only copy it could do is rewriting worn blocks. For M4 at full speed that is 5.65 GB/s per stack:
   - It would save 0.18 % of each link direction, 0.35 % of the HBM ports and 0.47 W of 227 W.
   - It saves no time. The flash needs 14.0 ms of programs per step against a pause of 7.0 ms, whoever copies.
   - It would cost 0.18 mm2 (8 pages per channel) to 1.4 mm2 (64 pages) of buffers per stack.
   - The specification does not support moving active data inside the die (l. 4958-4961) and gives the rewriting to the host (l. 4990-4998). The DMA of the compute die does it.
   - What would help is 128 instead of 64 programs at a time in `hbf_wr_core` (256 KiB more per channel): it halves the 14 ms.
3. **What the processor does.** It reads the core-die sensors, raises the alarm and CATTRIP, watches run, fatal and interrupts of 16 channels, and keeps a log of 64 entries. It also gives telemetry to the host, runs newly loaded programs, and tests ROM, RAM, registers and wires.
4. **What stays in fixed circuits:** all reads and writes, error correction, block management, start and tables, resets, throttling and shutdown, the maximum of all sensors, and the check of a downloaded program.
5. **The die behaves as before.** Held in reset it is proven equal to today's die for all inputs and all times (16 channels). Built without it (`MCU` = 0) it is proven equal with 2 channels. With the host's lock closed, no program can write a channel register or an image (proven).
6. **Shown with the real core in RTL, today's ROM and image (checker):** windows 1 and 3 passed today with WD_START = 400,000. Window 2 passed earlier, with the image of 11:31. The whole patched die with 16 channels passed; the inside of its channels is a light model.
7. **Start times.** Real core, 4 KiB memories, 50 us rounds: ROM speaks after 0.41 ms, answers after 1.14 ms, image confirmed after 2.50 ms. With product sizes (32 KiB, 1 ms rounds, ISS): 4.75, 6.03 and 10.5 ms. The old image is back 139 ms after a new one that hangs at once.
8. **Area:** at most 0.043 mm2 of cells and memories in the gap; the plan says 0.071 (0.109 with room), 0.160 is free.
9. **Clock:** the small blocks are far above their need. The core with PKT = 0 was not synthesised. The controller's PKT = 1 netlist gives 391 MHz between flip-flops; that is enough here (reference clock, at most 200 MHz) but misses the 650 MHz of the compute die.
10. **Layouts to make again:** `hbf_die_aon` (accepted today), `hbf_die_band0`, `hbf_die_band1`, and also `hbf_base_die_ch`. Its macros stay.
11. **After the restart** nothing was lost; three cut background runs were started again. Still missing: core synthesis with PKT = 0, a run of the repaired middle bench with its last 4 planted faults, five seeds per bench, one real flash channel, any layout.

## 2. Files for the repository (same paths under H)
- `rtl/hbf/`: `hbf_mcu.sv`, `hbf_mcu_ch.sv`, `hbf_mcu_fw.sv`, `hbf_mcu_heat.sv`, `hbf_mcu_link.sv`, `hbf_mcu_mid.sv`, `hbf_mcu_pkg.sv`, `hbf_mcu_rom.sv` (generated; rebuilt at 15:00, identical), `hbf_mcu_win.sv`
- `sw/hbf/`: `asm.h`, `build.py`, `common.c`, `crt0.S`, `hbf.h`, `image.ld`, `main.c`, `mutate_fw.py`, `rom.S`, `rom.c`, `rom.ld`, `test_fw.py`
- `formal/hbf_mcu_held.py`, `formal/props/hbf_mcu_held.sv`
- `flow/hbf_mcu_ch.mk`, `flow/hbf_mcu_ch.sdc`, `flow/hbf_mcu_mid.sdc`
- `docs/design/hbf_ctl.md`
- `tb/soc/hbf/` (the checker's): 13 files and `prog/`

They need the controller's files as well (`rtl/soc/ctl_core.sv` and the core, `tb/soc/ctl/iss.py`).

Patches in W; dry run against c534928 fits:
- **`hbf_mcu_die.patch`**: only after the owner's yes. Changes `rtl/hbf/hbf_base_die.sv`, `hbf_base_die_ch.sv`, `hbf_die_band.sv` (66 lines more, 9 less). `hbf_die_aon.sv` is not changed. With `MCU` = 0, `hbf_mcu_pkg` and `hbf_mcu_ch` must stay in the file list. After it, existing die benches need the checker's `tb/soc/hbf/run.py`.
- **`hbf_mcu_tb.patch`**: together with the new RTL files. `tb/hbf_die/run.py` and `tb/hbf_top/rams.py` then leave out `hbf_mcu*`.
- **`hbf_mcu_docs.patch`**: `ontology/hbf_requirements.toml`. `docs/hbf_spec_coverage.md` is generated from it; points 10, 16 and 22 of `docs/design/round2.md` touch the same.

All other files under `rtl/` in the work copy equal c534928, so the results hold for today's circuits.

## 3. Numbers
| What | Value | Needed | Command; log |
|---|---|---|---|
| Held in reset, 16 channels | 372,172 of 372,172 signal pairs equal | all | `formal/hbf_mcu_held.py --nch 16 die`; W/held_die16.log |
| Blocks `ch`, `mid`, `mid0` in reset | 3, 5, 6 goals proven | all | same script; W/held_proofs.log (*) |
| `MCU` = 0, 2 channels | 46,820 of 46,820 equal | all | `--mcu 0 die`; W/held_die_no_mcu.log |
| Any program, lock closed | 7 goals proven | all | `wild`; W/held_wild.log |
| Planted faults of the proofs | 17 of 17 | all | `--faults`; also W/held_die.log |
| Clock crossings | 0 without a method; 11 of 11 planted holes found | 0 | W/cdc_mcu.log, cdc_mcu_10holes.log |
| Whole die, 16 light channels | passed: 7,754 host accesses, 116 commands (directed test; the 2 seeds differ only in power-up contents) | pass | `small.py die --seeds 1-2`; W/check/log/1_die.log |
| Core, window 1 (start, new image) | passed; 2,523,412 edges equal to today's always-on part | pass | `small.py core --seeds 1 --plus "+part=1"`; 3_core_w1.log |
| Core, window 2 (bad images) | old image back after 2.84 / 2.60 / 3.57 ms (bench watchdog 1 ms) | seconds | core_part2.log |
| Core, window 3 (heat, wild program) | passed: hot core die at the channels 2.96 us, CATTRIP 7.30 us, silent sensor 0.38 ms; wild program 373 reads, 0 writes | 1 ms | `small.py core --seeds 2 --plus "+part=3"`; 2_core_w3.log |
| Host reads beside a running program | 2,466,783 in six runs, longest 27 lclk cycles | answered | same logs |
| Processor reads / writes a channel register | 1.82 / 0.84 us | 1 ms per round | W/smoke/mid_seed1.log |
| Firmware tests on the ISS | 11 of 11 | all | `sw/hbf/test_fw.py`; W/fw_test.log |
| Planted firmware faults | 13 of 13 | all | `sw/hbf/mutate_fw.py`; W/fw_faults.log |
| Product start times (ISS) | 4.75 / 6.03 / 10.5 / 139 ms | seconds | `test_fw.py --bank 15 product`; W/fw_product_15.log |
| `hbf_mcu_ch`, 16 x | 179 um2; 3,784 MHz lclk, 275 MHz reference | 1,150; 200 MHz | W/syn_mine.sh; W/syn/*.sta |
| `hbf_mcu_mid` | 1,657 um2; 1,580 MHz | 200 MHz | same |
| `hbf_mcu_rom` | 230 um2; 0.29 ns | 5 ns | same |
| Core, PKT = 1 (upper bound) | 9,179 um2; 2,554 ps = 391 MHz without the reset net (146 MHz with it: no reset tree before the layout) | 200 MHz here | W/core_sta/core_sta.log |
| Three memories of 32 KiB | 0.0333 mm2, calculated | - | - |

Synthesis is ASAP7 typical without wires. (*) That log still holds two "NOT FOUND" lines of an older die comparison; W/held_die.log replaces them.

## 4. Done and not done
1. **RTL and lint: done.** 0 messages in `hbf_mcu*`; whole patched die linted with 2 channels only (16 need 7.8 GB).
2. **Own bench, 5 seeds: in part.** Wire ends 3 seeds; middle part 3 seeds of 60 operations. Seeds 4 to 10 of the middle part showed only two mistakes of the bench. I traced seed 5 (debug strap on, the write was allowed). The repaired bench has not run.
3. **Planted faults: in part.** Wire ends 18 of 19, the last found by the proof. Middle part 27 of 31: numbers 24 and 28 the old bench could not see, 31 and 35 are too rare. My last try ended in the build (W/mid4.log). Command: `python3 tb/soc/hbf/mutate.py mid --seeds 1-5 --ops '{"mid": 60}'`.
4. **Synthesis: done for the three small blocks.** Core with PKT = 0 not done: `W/syn_core.sh`.
5. **Rate: done.** The NPU's read path is not touched: equality is proven for the silent processor. With a running one, only register traffic was measured, not NPU data reads.
6. **Joined with neighbours: in part.** Done with `hbf_die_aon`, core, ROM, memories, 16 wire ends, and the whole die with light channels. Not done: one real flash channel (`tb/soc/hbf/small.py chan`), and `tb/hbf_die/run.py` with a running processor.
7. **Page: done** (`docs/design/hbf_ctl.md`).

Before a layout two moves in the hierarchy are still to be written: `hbf_mcu_fw` out of `hbf_mcu_mid` to the memories (then about 175 instead of 368 wires to the gap), and a common top for `hbf_die_aon` with the rest. After them `hbf_die_aon` is at most 64 % full; the floor plan says 61 %.

A proof of the download alone gave no answer in time. It is not in the files (W/open_proof).

## 5. Faults
No new fault found in the frozen files. Faults in my own circuits and firmware, all repaired today:
- `hbf_mcu_ch.sv` (about l. 96): the request at the register port was not a copy, so a refused request could move the one before it.
- `hbf_mcu_mid.sv` l. 99: a very short dip of `vdd_ok` could be missed.
- `hbf_mcu_mid.sv` l. 98: `por_n` reset two flip-flops without a synchroniser.
- `hbf_mcu_mid.sv` l. 204-232: closing the lock during a write cut the frame. Smallest test W/smoke/run_lock.sh: before 217 wrong, now 0.
- `sw/hbf/main.c`: the image added itself up in one go (about 5 ms at 32 KiB), and the core no longer slept after 43 s.

For the controller's designer (told in mail/ctl.md): the multiplier path of the core, 2,554 ps, misses 650 MHz by 1,016 ps.

## 6. Questions for the owner
1. Processor yes, copy engine no: agreed? Then `hbf_mcu_die.patch` goes in and the four layouts above are made again.
2. Programs are lost with the supply, so the host loads them after every power-up. Is that acceptable for this round? Keeping them in flash means changing finished blocks.
3. Still missing against the specification: test port IEEE 1500, and self test of the flash cells and vertical connections. A signature is only a "might" there. Which are wanted in round 2?
4. The 10 wires per core die for its temperature (`ts`) are my assumption; the specification leaves this to the vendor.

