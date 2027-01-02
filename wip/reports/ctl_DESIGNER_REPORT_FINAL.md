# Controller (RISC-V) and its firmware: final report, 26 Dec 2026, 14:55 UTC

Folders used below:
- R = `$S/dbg/soc/ctl` (work copy; nothing committed)
- W = `$S/dbg/soc/work_ctl` (logs, patches, jobs)

## Summary
1. **The controller exists as circuit and program and works in simulation. Its clock target is missed.** It has an Ibex core, 128 KiB RAM, boot ROM, debug access, network port, and register access to DMA and links. The program has 12,916 bytes.
2. **On the real circuit (RTL, cycle by cycle):**
   - It boots in four ways on both kinds of die and refused 23 of 23 damaged programs.
   - The installed program (ctl.bin sha256 3d62e231…) plays step tables of two M4 layers (108 records in 2 steps) and one V4.1-Flash layer (242 records in 2 steps), random tables, copies and events.
3. **With the real DMA circuit (repeated today with the DMA files of 14:06, identical to its folder at 14:46):**
   - 1 MiB went from HBM to flash and back to another place in HBM. 4,096 words of 256 bytes were compared with the original pattern, 0 wrong.
   - The same with a page that fails its first programming: the copy was given again, 0 wrong.
   - Flash care ran 24 steps with one worn superblock rewritten: 4,800 records and 2,048 flash pages compared, 0 wrong. **This run used the DMA files of 12:57 only.** The DMA changed at 13:29 and 14:06.
4. **Not in that join:** the real network, tiles, HBM controller and link ends. 31 of the 32 channels, the flash cells and the HBM port are models. The flash-care run used a program built with blocks of 16 pages.
5. **No step of a model has run on the real circuit with real neighbours.** The tables are made by the bench, and no real weights flow.
6. **Only on the model of the instruction set (all 32 cases good):** pauses, lost pages, blocks that fail for good, hot stack, silent bus, dead nodes, damaged tables, tokens, start of the base dies. The same care cases for the circuit (`run.py care`) are written but have never run to an end.
7. **Rate: 81.5 cycles per record on average, 150 allowed.** It is 82.7 with slow HBM and 87.6 with very slow HBM. This is one seed, with neighbours as models.
8. **Clock: 392 MHz after synthesis without wires.** That misses 650 MHz by 1,016 ps and the chip's 500 MHz by 554 ps.
   - The main cause is a single-cycle multiplier setting (see "Clock" below).
   - The rate would still hold: 81.5 x 2.55 ns = 208 ns of 300 ns allowed (calculated).
9. **Area: about 0.09 mm2, plan 0.093, place 0.20.** Core cells are 0.0092 (synthesis), memories 0.0725 (calculated), DMA registers and crossings about 0.007 (estimated).
10. **Pause for rewriting worn blocks (package simulation, calculated):** M4 loses 4.1 to 4.7 % speed, V4.1-Flash 1.2 to 1.3 %. Without a pause V4.1-Flash never rewrites a block, and M4 falls behind.
11. **New today: the V4.1-Flash value only works if table word 4 (WINDOW) also contains the pause: 3.38 ms, not 2.88.** With 2.88 ms, 23 of 24 steps were held up by 0.49 ms and no page was written.
12. **Restart at 13:45:** no files were lost. The DMA test and the synthesis had to be started again; the care run on the circuit was killed and is still missing.

## Clock
- The slowest path runs from the instruction register through 13 small buffers in a row (about 480 ps), the register file and the multiplier, all in one cycle.
- The setting is `RV32MSingleCycle` in `R/rtl/soc/ctl_core.sv:144`. The program has only 28 multiplications in 4,281 instructions.
- Proposed next step, not tried: `RV32MFast`, then repeat the Ibex comparison, `frame` and the synthesis. I cannot promise 500 MHz. The RAM address alone is ready only after 1,794 ps.
- `W/syn/log.txt` says 146 MHz. That is the processor's reset: one gate drives 1,778 flip-flops, and the layout has not yet added its buffers. The 392 MHz leaves out this one net.

## Files for the repository
| Path | Content | Licence |
|---|---|---|
| `R/rtl/soc/` | `ctl.f`, `ctl_core`, `ctl_sync`, `ctl_uart`, `pkt_if`, `reg_cdc`, `csr_chain`, `dma_regs`, `ctl_mem`, `ctl_tile` (.sv); 1,760 lines | own |
| `R/sw/ctl/` | 18 files, 1,569 lines; `out/` is generated and stays out | own |
| `R/tb/soc/ctl/` | 31 files, about 8,000 lines | own |
| `R/flow/ctl_core.mk`, `ctl_core.sdc`, `reg_cdc.mk`, `reg_cdc.sdc`, `ctl_cdc.py` (all in `R/flow/`) | flow, crossing check | own |
| `R/docs/design/ctl.md` | page, 361 lines | own |
| `R/third_party/ibex/` | 76 files, 1.5 MB, commit 35c95d7a; one line split in `ibex_top.sv` | Apache-2.0 |
| `R/third_party/riscv-dbg/` | 25 files, 0.3 MB, unmodified. `cdc_reset_ctrlr.sv` has no licence line of its own; the folder's LICENSE covers it | Solderpad 0.51; debug ROM partly Apache-2.0 (SiFive) |
| `R/third_party/lint.vlt`, `R/third_party/README.md` | the README existed; two rows added | own |

The join bench is not in the repository (`W/smoke/tb2.sv`, `build3.sh`, `mktab5.py`).

**To build the program again:** Ubuntu packages clang, lld, llvm 18.1.3 and Python 3 without modules; then `python3 sw/ctl/build.py`. It takes under 1 s, and the rebuild at 14:09 gave identical bytes. The benches need Verilator 5.054, Python 3.13, cocotb 2.1.0 and a C compiler.

## Numbers
Run the commands in R after `. W/env.sh`.

| What | Value | Needed | Command | Log |
|---|---|---|---|---|
| Cycles per record, HBM 30–60 / 100–200 / 300–400 cycles | 81.5 / 82.7 / 87.6; longest gap 95 / 174 / 405 | 150 | `KEEP=1 FW=$W/fw_h CASE='\.(rate\|random_table)$' WORKDIR=f2 python tb/soc/ctl/run.py firmware` | `W/log/checker_firmware_rate_1304.log` |
| Reset to "waits for commands" | 61,260 cycles (0.12 ms) | – | `run.py firmware` | `W/log/checker_firmware_1303.log` |
| Boot; damaged programs refused | 2 of 2 tests; 23 of 23 | all | `run.py boot` | `W/log/checker_boot_1157.log` |
| Join, DMA 14:06, LOAD | 128,408 cycles, 0 of 4,096 wrong | 0 | job `21_join_now` | `W/log/21_join_now.log` |
| Join, DMA 14:06, failing page | 184,602 cycles, 512 programs, 0 wrong | 0 | same | same |
| Join, DMA 12:57, flash care | 915,780 cycles; 2,048 programs; 128 of 128 planes; 0 cycles outside the window | 0 | job `18_join_play` | `W/log/18_join_play_lead.log` |
| Clock limit of the core | 2,554 ps (392 MHz) | 1,538 ps; chip 2,000 | job `24_sta_core` | `W/log/24_sta_core.log` |
| Cells of the core | 75,000 cells, 8,234 flip-flops, 0.0092 mm2 | – | job `12_synth_core` | `W/syn/log.txt` |
| Memories (calculated) | 0.0725 mm2 (RAM with one port instead of two: 0.0444 instead of 0.0671) | – | `flow/ram_macro.py` | `W/log/mem_area.log` |
| Clock crossings | 14,224 flip-flops, 273 ways, 0 without a method; 5 of 5 planted holes found | 0 | `python flow/ctl_cdc.py [holes]` | `W/log/cdc_full.log`, `cdc_holes.log` |
| Ibex against the model | 367,840 instructions, 4,326 interrupts, 0 wrong | 0 | `tb/soc/ctl/run_isa.py` | `W/results/isa_orig_12x3000.log` |
| Short pause at real times (model of the core) | word 4 = 3.38 ms: superblock of 131,072 pages done after 40 steps, each held 0.51 ms | – | `W/tmp/pz/short_pause_real.py` | `W/log/short_pause_real.log` |

## The seven points
1. **RTL and lint: done.** Lint gives 0 warnings.
2. **Own bench, at least 5 seeds: not fully done.** `dma` ran 5 seeds (24 of 25 tests; the 25th was a bench fault, repaired). `frame` ran 4, `packet` 1 full and 2 in part, `firmware` 1.
3. **Planted faults: more than 10 caught, but not all.** Of 42 circuit faults 36 are caught. Not caught: 4, 32, 42. Not played: 50, 51, 52. Of 29 program faults 4 are caught (84, 86, 87, 88); the rest did not run to an end. Command: `python -B tb/soc/ctl/mutate.py`.
4. **Synthesis: run, clock target missed.** `dma_regs`, `csr_chain` and the base-die variant (`PKT=0`) are not synthesised.
5. **Rate: done**, with neighbours as models.
6. **Joined with neighbours: in part.**
   - Done: network with `pkt_if`, base die with 16 channels, DMA with one real channel. In the base die, windows 1 and 2 passed; window 3 gave two bench messages.
   - Not done: tiles, HBM controller, link ends.
7. **Page: done.**

**Open runs, with command:**
- Flash care with the last DMA files: `dbg/slot W/take.sh 23_care_last` (the bench is already built).
- Care on the circuit: `KEEP=1 FW=$W/fw_h WORKDIR=f3 python tb/soc/ctl/run.py care`.

## Faults
**Repaired in the circuit**
- `pkt_if.sv:353,365`: TAKE took the row that a store was waiting for.
- `dma_regs.sv:92,140,143`: a fifth command was possible while an answer was unread; fields of a copy command were lost.
- `ctl_tile.sv:96`: a gate stood before the synchronisers.
- A SYNC livelock; late node answers were taken for the next access.

**Repaired in the program (`sw/ctl/care.c`)**
- A chunk with unnamed lost pages was written back.
- A superblock was rewritten twice or for ever.
- The care's own lost pages and old link counts spoiled a step.
- The pause waited for a hot stack.

**Open, with patch (not applied, tests to repeat afterwards)**
- `W/patch/dma_regs_t_prog.patch`: T_PROG 1,220 → 1,266. Until then a page may end up to 0.7 us after its window; no data are lost.
- `W/patch/pkt_if_places.patch`: a long chain of 130 choices when reading PLACES; proven equal.

**For the table maker (`tools/soc`), written in the page**
- LEAD must be at least erase + program (3.08 ms), otherwise the planes answer late. V4.1-Flash has 0.32 ms.
- WINDOW must contain the pause.

**In other people's files**
- `docs/design/soc.md:194-195, 225`: `flip` contradicts "a step can be repeated".
- `rtl/link/npu_link_events.sv` keeps only the last page per lane that wants a refresh.

**Missing by design so far**
- Error correction of the RAM, and a second core for checking.
- Full sampling and draft handling; admission and cancelling of requests.
- Sending administration commands.
- Registers on the 3 to 11 mm wires to the 32 strips.

## Questions for the owner
1. Is a speed loss of 4 to 5 % (M4) and about 1 % (V4.1-Flash) for rewriting worn blocks acceptable? By the package simulation, 128 programs at a time instead of 64 would cost M4 nothing. What that means for the flash's power has not been looked at.
2. Shall the controller's RAM get error correction in the next round?

## State of my jobs
- Nothing of mine is running, and the container with the higher weight has ended.
- The background task of the synthesis hit its 50-minute limit after the synthesis had finished. Only an extra timing calculation was cut; I repeated it.
- Nothing in this report comes from memory, and there is nothing new to save there.

