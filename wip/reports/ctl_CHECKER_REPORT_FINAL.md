CHECK OF THE RISC-V CONTROLLER AND ITS FIRMWARE, final report, 26 Dec, 14:53 UTC

Short names: C = $S/dbg/soc/ctl (work copy), W = $S/dbg/soc/work_ctl (logs). Run `. W/env.sh` before any command; commands run in C.

## 1. Summary
- **Verdict:** I know of no open design fault in the parts I tested. The check is not complete, so I would not sign the controller off yet.
- **State checked:** `ctl_core` 12:17, `pkt_if` 12:59, `dma_regs` 13:21, program 3d62e2317e3887b2 (12,916 bytes), ROM 606c8b12.
- **Planted circuit faults: 39 of 42 played, 36 caught, 3 not caught (4, 32, 42), 3 not played (50, 51, 52).** "All caught" is therefore not met.
- **Planted program faults:** 23 of 23 played are caught, on the instruction-set model only. 7 of the 30 were not played to an end.
- The planted faults paid off. Four (5, 9, 20, 29) first went unnoticed because my benches were too weak; I sharpened the benches and they are caught now.
- **Rate:** 81.5 to 87.6 cycles of 2 ns per record; 150 are allowed.
- **Largest gap 1:** my bench ran the complete tile with the real program on RTL with one seed only, and with `pkt_if` of 12:17 and `dma_regs` of 12:08, before their last repairs. On the present circuit only the designer's joins ran.
- **Largest gap 2:** only `dma_regs` has five seeds.
- **Largest gap 3:** there is no synthesis number yet. The run was still going at 14:43.
- No step ran at real model size. Shares of a real step are calculated, not simulated.

## 2. Files
Mine, all in C/tb/soc/ctl/ (31 files, about 8,000 lines, lint exit 0):
- **Benches:** `tb_ctl.sv`, `tb_dma_regs.sv`, `tb_isa.sv`
- **Tests:** `test_frame.py`, `test_packet.py`, `test_dma_regs.py`, `test_boot.py`, `test_firmware.py`, `test_care.py`, `fw_virt.py`, `fw_care.py`
- **Own reference models:** `iss.py`, `hart.c`, `frame_map.py`, `packet_map.py`, `virt.py`
- **Planted faults:** `mutate.py`; start: `run.py`, `run_isa.py`

I changed no file of the designer. Results are in W/results, W/log2 and W/check/last.

## 3. Numbers
| What | Value | Needed | Log |
|---|---|---|---|
| Cycles per record; HBM 30-60 / 100-200 / 300-400 cycles | 81.5 / 82.7 / 87.6 | at most 150 | results/tile_rate_random_1.log |
| Longest gap between records, same three cases | 95 / 174 / 405 | - | same |
| Awake, small M4 table | 18,010 of 45,894 cycles (39 %) | at most 50 % | results/tile_models_events_1.log |
| Awake, small V4.1-Flash table | 30,245 of 53,234 (57 %) | at most 50 % | same |
| Share of a real step, **calculated** (records x 81.5 cycles) | M4 0.23 %, V4.1-Flash 2.4 % | at most 50 % | - |
| Interrupt, pin to handler | 7 to 9 cycles | - | log2/frame_4_a.log |
| Event out of sleep; 40 at once | 92 to 102; 2,369 cycles | - | results/tile_models_events_1.log |
| Copy command, 4 registers | 28 cycles | - | log2/dma_1-5.log |
| Reset to ready | 61,260 cycles | - | results/tile_models_events_1.log |
| Processor against my model, 12 seeds | 367,840 instructions, 0 wrong | 0 | results/isa_orig_12x3000.log |

The 57 % is above the limit only because the test steps are tiny. The rows for rate, awake share, events and reset come from the older tile simulator (gap 1).

## 4. Shown on the real circuit (RTL)
| Check (`python tb/soc/ctl/run.py ...`) | Seeds and result | Log |
|---|---|---|
| `run_isa.py`: untouched Ibex | 12 seeds, 0 wrong | results/isa_orig_12x3000.log |
| `boot` (circuit of 11:38) | seed 1: 2 of 2; 4 ways on both dies; 23 of 23 damaged programs refused | results/boot_1.log |
| `frame`, present core | seed 4: 12 of 12 | log2/frame_4_a.log, frame_4_b.log |
| `frame`, older core | seed 1: 11 of 12, the 12th was my bench; seeds 2 and 3 in part | results/frame_1_a.log |
| `packet`, `pkt_if` 12:59 | seed 1: 11 of 12; `window` failed by my bench, two of its four programs pass after the repair | results/packet_1_repaired.log |
| `packet` seeds 2 and 3 | 10 of 12 tests each; `window` (seed 2: 3 of 4 programs, seed 3: 1) and `everything` (1 of 4 each) in part. Five passes of seed 3 were seen at 14:04, their log is overwritten | check/last/p1.log, p2.log, log2/packet_2_*, packet_3_* |
| `dma`, `dma_regs` 13:21 | seeds 1 to 5: 24 of 25; the 25th was my bench, and the lap that failed passes after the repair | log2/dma_1-5.log, dma_seed3_repeat.log |
| `firmware`, tile, final program | seed 1: `models`, `events`, `random_table`, `rate` pass; M4 108 and V4.1-Flash 242 records exactly as expected, same binary | results/tile_*.log |

**Designer's joins** (I read the logs, I did not repeat the runs). Present `ctl_tile` with the real DMA in the real strip; flash and HBM port are models:
- **LOAD:** 4,096 words compared, 0 wrong, also with one failed program (`log/19_join.log`, `log/19_join_w1_long.log`).
- **PLAY with flash care:** 24 steps, 4,800 records, 0 wrong, 2,048 pages compared, 0 cycles of writing outside the window (`log/18_join_play_lead.log`).

## 5. Shown only on the model of the instruction set
Final program; `FW=W/fw_h SEEDS=1 python3 -B tb/soc/ctl/fw_virt.py <test>`; logs W/check/last/a1 to a9 and b1.
- **Seed 1 passes:** all flash-care tests except the four below, plus lost pages, dead node, tile error, bad tables, stop, copies.
- **Seeds 2 and 3 pass:** `tokens`, `bad_step_tokens`, `close_ends`, `no_tokens`, `bad_tables`, `dead_node`, `lost_page`.
- **Not confirmed on the final program:** `wishes`, `many`, `other_buffers`, `flash_up`. They passed on the two versions before it. Today `flash_up` and `other_buffers` were cut at 55 s without a result.
- **Boot ROM:** 58 of 58 cases (results/virt_rom.log).

## 6. Planted faults
Played one by one with W/check/play.py, which uses the list and the circuits of `mutate.py`; seed 1; logs log2/play_*.log. `mutate.py` itself has not run through in one go. Every test that caught a fault also passed without it on the same simulator, except `frame:program` (fault 1), which I only saw pass with fault 9 switched on.
- **Caught, core (10):** 1, 2, 3, 5, 6, 7, 8, 9, 10, 11
- **Caught, `pkt_if` (17):** 20 to 31 and 33 to 37
- **Caught, `dma_regs`/`reg_cdc` (9):** 40, 41, 43 to 49. Of these, 48 and 49 are the two faults that were really in the circuit.
- **Not caught:**
  - **4**, a late answer from before a restart goes to the new program. Five tries, also with the answer in the first 0 to 15 cycles after the restart. Exact reason not found.
  - **32**, the packet changes while it waits. By reading the circuit, it needs an ACK of the controller at that moment, and my test `everything` never causes one. Not closed.
  - **42**, an answer is shown before its error. The error is at most one round of 32 channels late, about as long as the program needs to look.
- **Not played:** 50 (link answer does not reach the bus), 51 (DMA interrupt on the wrong line), 52 (answers of the two chains swapped). They need the tile simulator with faults, which was not built.
- **Your kinds:** no fault of mine is named "ram_bad"; I took 9 (byte strobe of a RAM bank) for it. "Pause" is the new program fault 89, caught.
- **Program, caught (23):** 60, 61, 63, 64, 66 to 72, 75, 77, 79, 80, 82 to 89, some on earlier program versions. **Not played to an end:** 62, 65, 73, 74, 76, 78, 81.

**Proposal to the designer, not done:** two assertions would cover 4 and 42: `d_rvalid` only when the core has an access of its own open, and `h_some |-> !eh_v[at_q]`.

## 7. Bench faults repaired
- **Values read too early:** parameters at time 0 (`regions`, `stress`, `pins`). Counters that counted before the first reset (`e_win`, `e_bus`; the latter was the failure of `dma` seed 3, measured at the 1,000 ps edge).
- **Wrong model:** a write to PLACES of a node that does not exist was allowed (the circuit was right); accesses across a word border.
- **Timing in the bench:** trace switched off before the last store had retired; bus patience in `register_bus`.
- **Tools:** two runs in one build folder; `mutate.py` destroyed `always_ff @(posedge clk)`, so the core and packet faults could not be built before 14:22.
- **Sharpened today:** `watchdog`, `masks`, `regions`, `places`, `full`, `commands`, `register_bus`. The new `commands` passes laps 0 (seed 3), 3 and 6 (seed 1); a run of laps 0 to 5 in one piece was cut at 290 s.

## 8. Design faults found, all repaired by the designer and tested again
**`pkt_if.sv`** (tested again with `packet`, seeds 1 to 3)
- TAKE took the row of a waiting store (`take_now`). Smallest test: `window`, seed 1.
- Late answers of HBM or a node hit the next access; a silent port; SYNC threw lines away; part writes to PLACES; reset value of ROOMQ.

**`dma_regs.sv`** (tested again with `dma`, seeds 1 to 5)
- Fields written while a command waits were lost. Smallest test: `one_command`.
- A command's place was free before the program had read DONE (lines 92 and 140). Smallest test: `commands`.

**`ctl_tile.sv`:** OR gate in front of the interrupt synchronisers, line 96. Found by the designer; checked by the designer's clock-crossing script, not by a bench of mine.

**Program** (tested again on the instruction-set model)
- LOST never cleared; old buffers written to flash; tokens of a bad step; watchdog not fed while tokens are missing; refused copy counted as written; END/QUIET not reset; unnamed lost pages written as good weights.
- Pause waited for a hot stack (`care.c`, `care_behind`).
- Found by the designer, confirmed by my tests: superblock written twice; steps repeated for pages only the flash care had missed.

**Open remarks:** characters typed while a line waits are lost. With word 21 above 0 the pause can end while another superblock is still being erased.

**Two rules for the step tables, from the designer:** LEAD (word 5) must be longer than erase plus program. Word 4 must include the pause; for V4.1-Flash 3.38 ms, because with 2.88 ms no page is ever written.

## 9. The seven points of the brief
1. **RTL style, lint:** my bench is lint clean. The RTL style is the designer's statement; I did not review it separately.
2. **Bench, at least 5 seeds: partly.** Own reference, random traffic, back-pressure and assertions exist. Five seeds only for `dma`.
3. **At least 10 planted faults, all caught: not met.** 36 of 39 played.
4. **Synthesis: not done.** Known so far, from the designer: memories 0.0725 mm2, or 0.0497 with single-port RAM; plan 0.093 mm2 for everything.
5. **Rate: met in simulation** on the older tile build. The busy share is met only by calculation.
6. **Joined with neighbours: done by the designer** (DMA, strip). Not with the real mesh or a real HBM port.
7. **Page docs/design/ctl.md: exists** (357 lines). I compared the parts my tests use, not every number.

## 10. Not covered
Real mesh routers, both controllers together, tables of real length, limits at full length, metastability, base-die variant PKT=0, timing and area.

**Next, in this order:**
- `rm -rf W/build/tile; FW=W/fw_h SEED=1-5 python tb/soc/ctl/run.py firmware`, then the same with `care`
- `ONLY=50-52 python -B tb/soc/ctl/mutate.py`
- `KEEP=1 SEED=1-5 python tb/soc/ctl/run.py packet`, then `frame`
- `python3 -B W/check/try_faults.py 62 65 73 74 76 78 81` with FW set

## 11. Restart, conduct, questions
- **Restart:** only running processes were lost. The `dma` run and the simulators for the planted faults were done again; what is missing is listed above.
- **Two things to know:**
  - At 13:57 I deleted `build/dma` while the designer's run was using it. The designer says it finished anyway, with the same results.
  - After your yes, up to four of my light simulations ran side by side outside the queue, not strictly one. Nothing of mine is running now.
- **Questions for the owner:** none from my side.

