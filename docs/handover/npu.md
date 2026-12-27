# npu: blocks of the compute (NPU) die, strip of a flash channel, attention tile

State 25 December 2026, 23:00 UTC. Units: um, mm2, ps, mW. TT = 0.70 V 25 C, SS = 0.63 V 100 C, FF = 0.77 V 0 C. "Trial" = small own run outside the queue.

**26 December, 02:33 UTC (not by the author of this note):** another agent has gone on with these layouts, commit a8b6a1c: outlines of all blocks in `lay/npu/outl/`, memories for the HBM controller and the router in `lay/npu_rams/`, five jobs in `lay/jobs/` (`hbm_ctrl_ram`, `router_unit`, `mac_tile_fp4_core`, `attn_tile`, `npu_channel`). Since 02:47 UTC (commit 8df81cc) `attn_tile` and `npu_channel` have their wires, their files are in `gds/`. The new attention tile stands in `rtl/attn/`. Since 03:30 UTC (commit 0c6bf9b) `npu_rd_lane`, `npu_hbm_end`, `npu_edge_a` and `mac_tile_fp4_core` have their clock tree: the three blocks that stopped, as told below, are repaired (a wider gap between two memories of the read lane; memories of the other two get their clock and their write data at matching times, `flow/npu_hbm_end_pre_cts.tcl` and `flow/npu_edge_a_pre_cts.tcl`). Databases of all four: branch `layout-databases`. State and what is still wrong: [layout_state.md](../layout_state.md).
Since 05:05 UTC (commit 5c7ac70) `eng_reduce` is accepted, the first of the blocks inside a strip that this agent finished; `swiglu_lane` was finished before. Since 05:12 UTC (commit 6f5e069) `npu_disp` is routed, 1,139 / 779 / 1,543 MHz (TT / SS / FF). Its reading check, which had never run (see "NOT proven"), has passed now, and two supply straps that ended too early were made longer: accepted as `npu_disp_asap7_1000_cg_e1`. `mac_tile_fp4_core`, `npu_mid_core`, `npu_flash_end`, `npu_edge_a`, `npu_edge_b` and `attn_group` have such straps, too, and need `lay.py ends` behind their routing ([HANDOVER.md](../../HANDOVER.md), section 4, step 3).
`attn_head` is accepted since 26 December, 10:19 UTC (commit b243d4a), 1,041 / 700 / 1,376 MHz (TT / SS / FF); its checks were repeated here from the archive: 225 of 227 values came out the same, the two others are the voltage drop on VSS, 9.8 mV at most instead of 9.0, together with VDD 20.8 of the 35 allowed. It has the two result ports of today's circuit. The tile needs eight for its full speed, so this head will be laid out once more if the owner decides for eight (section 3, point 1).
The new attention tile passes its 18 tests at 8, 16, 32 and 128 rows; its speed at 128 rows was measured with the memory size of the layout, too (`BANK_LG=6`): [notes_attn.md](../notes/notes_attn.md), "Numbers".

## 1. What I own

Circuits (`rtl/...`, first 8 digits of md5; "=" same as in the common set, "NEW" differs, see FILES):
- strip of one channel (16 per flash stack): npu/npu_channel 67c3cf0e =, npu_strip a9d40b1c =, npu_spine 77145567 =, npu_kit 28e17d3a =, npu_act_seg fc7d26d2 =, npu_rd_lane d7ea8bef =, npu_rd_core 2ccde340 =, npu_link_tx 70ecf74d =, npu_edge_a aa10ef20 =, npu_edge_b 1df79c25 =, npu_mid_core 28bf403b =, npu_hbm_end ced31fca =, npu_flash_end 7dd06870 =, npu_disp c9d77485 =, npu_results ac270763 =
- link end of the compute die: link/npu_host b051a32d, _rx d3bf79f7 (dead start repaired by link 21:31), _tx bb007d16, _give 19198fca, _wr a4c2fa4d, _ctl b136eeee, npu_link_host 1b9cc274, npu_link_csr bf2d7246, npu_link_events f8bb4fba; all =
- cut into core and memories for the layout: hbf_rd_lane_ctl 53adcee2 =, hbf_rd_lane_dp 14d813c5 =, weight_stage_ctl c33b90df =, engine/eng_reduce ce6e769c = (one more register, was 1,264 ps), vec/swiglu_lane 98713839 =, vec/swiglu_q4 581efbf3 =, vec/norm_rope_unit 053e7af8 =, vec/router_top4 365b7764 =, vec/block_topk cfbf2c01 =, attn/fp8_row_core 93060c60 =, attn/attn_norm 124f5391 =, attn/attn_load c8751bfa =
- attention tile, changed today 19:50 to 21:46: attn_tile 382d94aa, attn_group 60faefbd, attn_head 39c8baf8 NEW; attn_turn eaf6f5ec, attn_trunk d877bee9, attn_spine 2601f133 NEW FILES

Flow files and tools: see FILES. Plans: `lay/plan/npu_die.*` (compute die), `lay/flow/npu_strip_place.txt` (strip), `lay/flow/attn_tile_place.txt` (attention tile).

## 2. State

**No NPU block of mine was finished at 23:00 on 25 December; six of the table are accepted since, their rows say so. The base die had priority; everything below stands in the queue** (`python3 lay/flow/lay.py status npu`).

Stage reached in the queue at 23:00. "Clock tree" = placed, clock tree built, not routed. MHz and mW: estimate of `lay/flow/quick.py` at TT, calibrated on 9 finished blocks (error of the clock after the clock tree: median 1.8 %, worst 4.6 %); register to register only, pins not judged. "Read" = design as the synthesis has read it, compared with the RTL at every clock while the tests run.

| Block | Size um | Stage | Cells | MHz | mW logic + memories (upper limit) | Read |
|---|---|---|---|---|---|---|
| npu_act_seg, 32 memories for activations and results | 243.648 x 743.04 | clock tree | 66,317 | 1,608 | 33.4 + 57.5 | equal, 30 registers, 1.9 M clocks |
| npu_spine, clock, reset, numbers of the strip | 5.184 x 6,594.96 | clock tree; own trial routed, 0 violations | 48,758 | wires only | 1.3 | no result (checking step) |
| npu_flash_end, edge to the base die, level 3 | 649.728 x 1,346.544 | clock tree, macros as outlines | 39,718 | 1,227 | 7.9 | equal, 3 of 3 tests |
| npu_disp | 276.48 x 165.888 | accepted since 26 December (another agent, commit 6f5e069; two supply straps made longer since) | 27,891 | 1,139 after routing | 8.0 + 3.5 | no result (checking step) |
| npu_strip, whole channel, level 3 | 649.728 x 6,596.256 | clock tree in the queue; own trial with all wires drawn; macros as outlines | - | - | - | - |
| attn_head, two result ports | 285.12 x 174.96 | accepted since 26 December (another agent, commit b243d4a); to be laid out once more with eight ports | 79,004 | 1,041 after routing | 85.3 with its 67 memories | equal, 5 of 7 tests; the other two fail with the RTL alone, too: the bench of that day overwrote operands in the smaller memory |
| fp8_row_core | 90.72 x 63.504 | accepted since 26 December | 27,576 | 1,090 after routing | 13.2 | see below |
| swiglu_lane | 93.312 x 60.48 | accepted since 25 December | 23,706 | 1,124 after routing | 11.0 | equal, 7 of 7 tests |
| weight_stage_ctl | 194.4 x 99.36 | clock tree | 83,132 | 1,090 | 18.1 | no result (checking step) |
| eng_reduce | 94.608 x 94.608 | accepted since 26 December (another agent, commit 5c7ac70) | 35,510 | 1,249 after routing | 17.3 | equal, 221 registers |
| router_top4 | 98.928 x 98.28 | accepted since 26 December (another agent, commit ebc5aec) | 41,810 | 1,121 after routing | 20.9 | equal, 7 of 7 tests |
| block_topk | 132.624 x 132.3 | accepted since 26 December (another agent, commit 53ec802) | 75,599 | 1,186 after routing | 34.9 | equal, 6 of 7 tests, 1 skipped |
| npu_rd_lane | 158.976 x 1,021.248 | clock tree since 26 December (another agent) | 49,150 | 916: 92 ps short of 1 GHz in 570 paths | 12.4 + 14.1 before the clock tree | equal, 135 registers |
| npu_hbm_end | 243.648 x 64.8 | clock tree since 26 December (another agent) | 26,389 | 1,426 | 6.3 + 69.7 before the clock tree | equal, 69 registers |
| npu_edge_a | 641.952 x 139.968 | clock tree since 26 December (another agent) | 43,526 | 1,479; 14 paths 118 ps late | 17.3 + 97.7 before the clock tree | equal, 68 registers |
| norm_rope_unit | 285.12 x 238.464 | accepted on 26 December, 10:46 UTC (another agent) | 92,878 | 1,003 | 31.6 + 12.0 before the routing | equal, 7 of 7 tests |
| npu_link_host | 641.952 x 138.24 | routed on 26 December (another agent), refused: 153 open places, 13 slow edges ([waiting](waiting.md), section 4) | 71,879 | 991 with pins | 17.7 before the routing | equal, 521 registers |
| npu_edge_b | 641.952 x 228.96 | clock tree, its hard macro as an outline (for the first phase only) | 51,320 | 1,043 | 21.2 + 109.0 | waiting |
| npu_mid_core | 641.952 x 134.784 | being placed, hard macros as outlines (for the first phase only) | 62,084 after synthesis | 787 after synthesis: TOO SLOW, look here first | 25.6 | waiting |
| attn_group, 8 rows | 192.672 x 554.688 | being placed, hard macro as an outline (for the first phase only) | 42,085 after synthesis | 952 after synthesis | 12.6 + 199.0 | waiting |
| attn_turn 391.392 x 70.848, attn_trunk 1,880.928 x 8.64, attn_spine 5.184 x 1,111.104 | | attn_turn and attn_spine accepted on 26 December, 14:02 UTC (another agent; the grid of attn_turn repaired); attn_trunk v2 accepted with two result ports ([details](waiting.md), section 23) | 7,765 / 2,319 / 8,249 | wires only | 20.5 busy / 1.4 / 0.2 | equal for attn_turn and attn_spine: 18 of 18 tests; 3 of 3 direct tests on the finished trunk |
| attn_tile, 128 rows, level 3 | 1,880.928 x 1,266.624 = 2.382 mm2 | flow files written, never run; 1,440 bus wires planned, all meet | - | - | - | - |
| npu_die, compute die | 858 mm2 | plan only: 64 attention tiles fit (96 do not), cuts 39 to 59 % of the tracks | - | - | - | - |

No block of mine has been routed in the queue. Three of these blocks had stopped in the clock step on 25 December; they are repaired since (see the top of this note).
What had stopped them: (1) npu_hbm_end, npu_edge_a: 2,744 and 2,088 ends below the hold limit, nearly all write data of memories (worst -48 and -123 ps at TT when the repair gave up after 3,048 and 6,532 added cells): most likely the memories tick later than the registers that feed them (measure it first with `sta.sh`, `depth.tcl`). Then give the memories an earlier tick, or a register on the falling edge in front of them as in npu_act_seg (its second register set), not more delay cells. (2) npu_rd_lane: one more free column beside x 71 to 72, y 780, or `-site_search_window 94 -row_search_window 5` for the placer.

The FP4 row, group and tile are not mine; their flow files already have the pin places the strip needs.

**Tests passed on today's files** (`lay/npu/sim/done.txt`): engine 10 of 10 (20:54, 4,389 s), speed of one channel 1 of 1 (19:41: 191.5 GB/s useful, link 192.0, HBM 111.6), swiglu 7 of 7 (again in the reading check, 20:00), attn_norm 1 of 1, eng_out 3 of 3, staging 2 pass 1 skip.
**Tests passed, but a file has changed since, to be repeated** (all stand in `lay/npu/sims.txt`): read lane 10 pass 2 skip (08:12; hbf_rd_lane_ctl changed 18:48), flash end 6 of 6 (17:41; npu_host_rx changed 21:31; repeated at 22:01 on today's files, 6 of 6: done), link end 33 of 33 functions and 12 of 12 rates (219.4 GB/s; before the event and register ports were added). The owner of the link has run npu_host in its final state against the base die: 36 of 36 (21:45).
**Attention tile (new files)**: 18 of 18 at 8 rows (21:46). 16 rows with two result ports: the first 8 of 18 passed, none failed, then ended by order at 22:50 during the ninth (reset_in_the_middle). **26 December: 18 of 18 at 16, 32 and 128 rows** (128 rows: the simulation takes 0.6 processor hours and 0.13 GB; building it needs more memory, see section 4). The first version failed 16 of 18, because jobs offered right after the reset were swallowed; now the head takes nothing for six cycles after its reset.
**NOT proven** (state of 25 December, 23:00; the blocks that are accepted since have rule check and three corners): no netlist test, no rule check, no three-corner timing for any block of mine. Four reading checks (`lay/runs/<run>.read`) ended without a result; no difference was found, they never ran: npu_disp (the bench tb/engine/tb_engine.sv looks into the block in lines 156 and 175, `dut.u_disp.u_dispatch`, `cfg_lines`; put these lines under `ifndef NETLISTS`), and three because of the checking step `lay/flow/gate_test.py`: weight_stage_ctl (the compiler was killed at the job's memory limit while it built the bench with random inputs), npu_spine (the RTL beside the design as read is built without the switch NPU_KIT_CELLS, so its blocks `r[i].u_leaf` do not exist), fp8_row_core (its own sub-modules, kept as modules by SYNTH_KEEP_MODULES, are taken for kit cells without a model; an earlier run of the check, 20:56, compared 67 registers over 1.1 M clocks without a difference, with 2 of 18 tests passed because of the fault of the attention tile that is repaired since). Link end works only with our own base die's sender frame (assumption). HBM4 PHY size 8 x 2.5 mm assumed. Clock tree of the die over 16 strips not designed. No layout prepared for the HBM controller (hbm_ctrl, 11,745 um2 after synthesis). Gearbox, HBM ports, mesh and vector tile exist only as outlines.

**Measured, needed for the next steps**: clock pin to registers (TT, estimated wires): npu_act_seg middle 425 (393 to 516), its memories 392; swiglu_lane 142; fp8_row_core 131. Spine: arrivals 759 to 2,003 ps TT, 951 to 3,036 SS, 631 to 1,434 FF; ticks deviate -196 to +204 ps from the plan (to be removed with `spine_model.py ... fix`). Long repeater lines scale 1.20 to 1.35 from TT to SS, cells 1.52. Two equal ticks at TT, one behind a line and one behind delay cells, are 110 ps apart at SS.

## 3. Next steps in order

Queue command for any block: `bash lay/npu/queue.sh <block>` (adds it with the right clock depth and memory; `FRESH=1` throws the old result away, `PRIO=84 FREE=1` = out of turn).
1. Attention tile: all tests are done (26 December). Next is its head with eight result ports, `NR=16` in `rtl/attn/attn_tile.sv`: with the two of today products with fewer than 4,864 inputs wait for their results to leave. It passes the same 18 tests at 128 rows; `attn_head` and the wires of the tile have to be laid out again. The head accepted on 26 December (`attn_head_asap7_1000_cg`, commit b243d4a) has two ports: a finished pattern for the next one, not the last word, if the owner decides for eight. Its output pins are weak: 1,305 of 1,459 hang on the smallest inverter (`INVx1`), so with 30 fF 296 edges take longer than the 320 ps at which the library ends, 223 of them at the right edge, where the results leave the tile. For the next head let `flow/host_ports.tcl` make small inverters stronger, too (today it changes `BUFx2` to `BUFx5` only), and start it before the global routing (`export PRE_GLOBAL_ROUTE_TCL = /proj/flow/host_ports.tcl` in `flow/attn_head.mk`). Tried on the database after its clock tree (typical corner, estimated wires): 275 slow edges before, 10 with the script as it is, none with 1,306 inverters made `INVx8`, for 299 cells more and 1.7 ps of set-up.
2. Before npu_edge_b, npu_mid_core and attn_group are ROUTED add them again with the finished macros: `FRESH=1 bash lay/npu/queue.sh npu_edge_b npu_mid_core attn_group` (now they stand there with `OUTL=1`, outlines made by `lay/npu/quick_macro.sh` from the macros' clock tree stage). npu_rd_lane still misses 1 GHz by 92 ps. Then let the queue route: npu_act_seg (announced 2,400 MB), weight_stage_ctl, eng_reduce, router_top4, block_topk, then the level-2 cores (fp8_row_core and swiglu_lane are accepted). Judge each with `lay.py check <run>`: 0 routing violations, set-up 0 or better with 200 ps for the neighbour at TT, hold in TT, SS and FF, rule check, netlist test.
3. After each core's clock tree measure its depth: `lay/npu/sta.sh <run> 4_1_cts 'source /t/depth.tcl'` (1 minute, 1 GB). When it is not 425, change IO_LATENCY in queue.sh and the depth in `joints.py` and add the core again.
4. Strip: `python3 lay/npu/joints.py places`; `python3 lay/npu/spine_model.py lay/npu/try/npu_spine_asap7_1000_cg again fix`; `FRESH=1 bash lay/npu/queue.sh npu_spine`. Before it: measure the depth of every core again after its new clock tree (step 3) and write it into `DEPTH` of `joints.py`, which has the values of the layouts stored on 26 December (npu_act_seg 425 ps, npu_edge_a 337, npu_edge_b 451, npu_mid_core 519, npu_hbm_end 227; tile and flash end not measured). The FP4 tile's groups start at 3.072 since then. `npu_spine` is the last of the cores.
5. Attention tile: trial of attn_turn (`python3 lay/npu/try.py attn_turn_asap7_1000_cg finish`, 1 GB), outline of attn_group (`lay/npu/outline.py`, add it to its table TREE; attn_head is finished, its LEF, Liberty files and GDS are in `gds/`), trial of attn_tile with outlines, then the queue.
6. Strip and attention tile through the queue when their macros are finished (strip about 3 GB announced; the trial needed under 1 GB for wires, its report was killed by the 900 MB limit).
7. Link tests on the newest link files: `lay/npu/link_test.sh <log> func`, `lanes NPU_TOP=1` (needs link_rst_n, adp_on, ev_v, xs, xa, x_irq in the model of the host).
8. `python3 lay/plan/npu_die.py` with the new sizes: strip 649.728 x 6,596.256, attention tile 1.881 x 1.267 mm.

## 4. Traps

- A block's IO_LATENCY must be the measured depth of its clock tree. 180 instead of 425 let the tool show +47 ps at pins that miss their neighbour by 160 to 198 ps.
- The macro placer shifts mirrored macros; exact places need `place_inst` or our `*_macros.tcl`. Macros may stand only on steps of 0.432 (tracks of M6 and M7 repeat every 1.728); a mirrored block has its M4 tracks half a pitch beside those of its parent.
- Every piece of a row between macros needs its own pair of M5 power stripes: check with `stripes.py` before the first run.
- Delay cells shorten the low phase of a clock and scale differently from repeater lines between the corners: use pairs of inverters and equal ways instead.
- A container with 2,048 cpu-shares gets about 1 % of a processor beside the queue's jobs (16,384 to 40,960).
- Variables of flow hooks that procedures use must be written `::name`: the hooks run inside a procedure.
- Output ports that are constant in the RTL become one tie cell plus a buffer per port, all in one corner. Name the tie cell per bit in the RTL instead (npu_kit, attn_trunk).
- Extraction stops with ODB-0420 at a port that is the pin itself: such nets get no wire.
- `tb/engine/run.py speed` must not run with weight_stage_ctl and npu_mid_core as netlists together.
- Never lint or build the attention tile at 128 rows without 4 GB free.
- A first phase (placement, clock tree) starts only when all runs named in MACROS are finished; folders named by an absolute path count as finished.
- Memories behind registers with the same clock pin need a planned earlier tick; left to the tool they tick last and thousands of delay cells do not repair it.

FINAL 23:00 UTC

FINAL 23:00 UTC
