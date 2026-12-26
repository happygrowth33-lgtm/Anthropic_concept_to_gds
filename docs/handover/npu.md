# npu: blocks of the compute (NPU) die, strip of a flash channel, attention tile

State 25 December 2026, 23:00 UTC. Units: um, mm2, ps, mW. TT = 0.70 V 25 C, SS = 0.63 V 100 C, FF = 0.77 V 0 C. "Trial" = small own run outside the queue.

**26 December, 02:33 UTC (not by the author of this note):** another agent has gone on with these layouts, commit a8b6a1c: outlines of all blocks in `lay/npu/outl/`, memories for the HBM controller and the router in `lay/npu_rams/`, five jobs in `lay/jobs/` (`hbm_ctrl_ram`, `router_unit`, `mac_tile_fp4_core`, `attn_tile`, `npu_channel`). Since 02:47 UTC (commit 8df81cc) `attn_tile` and `npu_channel` have their wires, their files are in `gds/`. The new attention tile stands in `rtl/attn/`. State and what is still wrong: [layout_state.md](../layout_state.md).

## 1. What I own

Circuits (`rtl/...`, first 8 digits of md5; "=" same as in the common set, "NEW" differs, see FILES):
- strip of one channel (16 per flash stack): npu/npu_channel 67c3cf0e =, npu_strip a9d40b1c =, npu_spine 77145567 =, npu_kit 28e17d3a =, npu_act_seg fc7d26d2 =, npu_rd_lane d7ea8bef =, npu_rd_core 2ccde340 =, npu_link_tx 70ecf74d =, npu_edge_a aa10ef20 =, npu_edge_b 1df79c25 =, npu_mid_core 28bf403b =, npu_hbm_end ced31fca =, npu_flash_end 7dd06870 =, npu_disp c9d77485 =, npu_results ac270763 =
- link end of the compute die: link/npu_host b051a32d, _rx d3bf79f7 (dead start repaired by link 21:31), _tx bb007d16, _give 19198fca, _wr a4c2fa4d, _ctl b136eeee, npu_link_host 1b9cc274, npu_link_csr bf2d7246, npu_link_events f8bb4fba; all =
- cut into core and memories for the layout: hbf_rd_lane_ctl 53adcee2 =, hbf_rd_lane_dp 14d813c5 =, weight_stage_ctl c33b90df =, engine/eng_reduce ce6e769c = (one more register, was 1,264 ps), vec/swiglu_lane 98713839 =, vec/swiglu_q4 581efbf3 =, vec/norm_rope_unit 053e7af8 =, vec/router_top4 365b7764 =, vec/block_topk cfbf2c01 =, attn/fp8_row_core 93060c60 =, attn/attn_norm 124f5391 =, attn/attn_load c8751bfa =
- attention tile, changed today 19:50 to 21:46: attn_tile 382d94aa, attn_group 60faefbd, attn_head 39c8baf8 NEW; attn_turn eaf6f5ec, attn_trunk d877bee9, attn_spine 2601f133 NEW FILES

Flow files and tools: see FILES. Plans: `lay/plan/npu_die.*` (compute die), `lay/flow/npu_strip_place.txt` (strip), `lay/flow/attn_tile_place.txt` (attention tile).

## 2. State

**No NPU block of mine is finished. The base die had priority; everything below stands in the queue** (`python3 lay/flow/lay.py status npu`).

Stage reached in the queue at 23:00. "Clock tree" = placed, clock tree built, not routed. MHz and mW: estimate of `lay/flow/quick.py` at TT, calibrated on 9 finished blocks (error of the clock after the clock tree: median 1.8 %, worst 4.6 %); register to register only, pins not judged. "Read" = design as the synthesis has read it, compared with the RTL at every clock while the tests run.

| Block | Size um | Stage | Cells | MHz | mW logic + memories (upper limit) | Read |
|---|---|---|---|---|---|---|
| npu_act_seg, 32 memories for activations and results | 243.648 x 743.04 | clock tree | 66,317 | 1,608 | 33.4 + 57.5 | equal, 30 registers, 1.9 M clocks |
| npu_spine, clock, reset, numbers of the strip | 5.184 x 6,594.96 | clock tree; own trial routed, 0 violations | 48,758 | wires only | 1.3 | no result (checking step) |
| npu_flash_end, edge to the base die, level 3 | 649.728 x 1,346.544 | clock tree, macros as outlines | 39,718 | 1,227 | 7.9 | equal, 3 of 3 tests |
| npu_disp | 276.48 x 165.888 | clock tree | 27,812 | 1,172 | 8.0 + 3.5 | no result (checking step) |
| npu_strip, whole channel, level 3 | 649.728 x 6,596.256 | clock tree in the queue; own trial with all wires drawn; macros as outlines | - | - | - | - |
| attn_head | 285.12 x 174.96 | clock tree | 78,933 | 1,035 | 33.7 + 54.0 | - |
| fp8_row_core | 90.72 x 63.504 | clock tree | 27,461 | 1,066 | 13.2 | see below |
| swiglu_lane | 93.312 x 60.48 | clock tree | 23,702 | 1,120 | 11.0 | equal, 7 of 7 tests |
| weight_stage_ctl | 194.4 x 99.36 | clock tree | 83,132 | 1,090 | 18.1 | no result (checking step) |
| eng_reduce | 94.608 x 94.608 | clock tree | 35,497 | 1,234 | 18.9 | equal, 221 registers |
| router_top4 | 98.928 x 98.28 | clock tree | 41,788 | 1,096 | 20.9 | equal, 7 of 7 tests |
| block_topk | 132.624 x 132.3 | clock tree | 75,555 | 1,171 | 34.9 | equal, 6 of 7 tests, 1 skipped |
| npu_rd_lane | 158.976 x 1,021.248 | placed; clock step STOPPED: 2 cells find no legal place | 42,317 | 908 | 12.4 + 14.1 | equal, 135 registers |
| npu_hbm_end | 243.648 x 64.8 | placed; clock step STOPPED: hold repair at its limit of added cells | 14,743 | 1,352 | 6.3 + 69.7 | equal, 69 registers |
| npu_edge_a | 641.952 x 139.968 | placed; clock step STOPPED: the same | 31,776 | 1,311 | 17.3 + 97.7 | equal, 68 registers |
| norm_rope_unit | 285.12 x 238.464 | clock tree | 92,791 | 988, just below the aim | 31.6 + 12.0 | equal, 7 of 7 tests |
| npu_link_host | 641.952 x 138.24 | clock tree | 71,237 | 1,052 | 17.7 | waiting |
| npu_edge_b | 641.952 x 228.96 | clock tree, its hard macro as an outline (for the first phase only) | 51,320 | 1,043 | 21.2 + 109.0 | waiting |
| npu_mid_core | 641.952 x 134.784 | being placed, hard macros as outlines (for the first phase only) | 62,084 after synthesis | 787 after synthesis: TOO SLOW, look here first | 25.6 | waiting |
| attn_group, 8 rows | 192.672 x 554.688 | being placed, hard macro as an outline (for the first phase only) | 42,085 after synthesis | 952 after synthesis | 12.6 + 199.0 | waiting |
| attn_turn 391.392 x 70.848, attn_trunk 1,880.928 x 8.64, attn_spine 5.184 x 1,111.104 | | clock tree, all three; attn_trunk and attn_spine also routed as own trials, 0 routing violations each | 7,765 / 2,185 / 8,249 | wires only | 4.0 / 1.4 / 0.2 | not entered in `lay/plan/sims.json` yet |
| attn_tile, 128 rows, level 3 | 1,880.928 x 1,266.624 = 2.382 mm2 | flow files written, never run; 1,440 bus wires planned, all meet | - | - | - | - |
| npu_die, compute die | 858 mm2 | plan only: 64 attention tiles fit (96 do not), cuts 39 to 59 % of the tracks | - | - | - | - |

No block of mine has been routed in the queue. The three stopped blocks do not start again by themselves; their databases up to the stop exist (`4_1_cts-failed.odb`).
Reasons and ways out: (1) npu_hbm_end, npu_edge_a: 2,744 and 2,088 ends below the hold limit, nearly all write data of memories (worst -48 and -123 ps at TT when the repair gave up after 3,048 and 6,532 added cells): most likely the memories tick later than the registers that feed them (measure it first with `sta.sh`, `depth.tcl`). Then give the memories an earlier tick, or a register on the falling edge in front of them as in npu_act_seg (its second register set), not more delay cells. (2) npu_rd_lane: one more free column beside x 71 to 72, y 780, or `-site_search_window 94 -row_search_window 5` for the placer.

The FP4 row, group and tile are not mine; their flow files already have the pin places the strip needs.

**Tests passed on today's files** (`lay/npu/sim/done.txt`): engine 10 of 10 (20:54, 4,389 s), speed of one channel 1 of 1 (19:41: 191.5 GB/s useful, link 192.0, HBM 111.6), swiglu 7 of 7 (again in the reading check, 20:00), attn_norm 1 of 1, eng_out 3 of 3, staging 2 pass 1 skip.
**Tests passed, but a file has changed since, to be repeated** (all stand in `lay/npu/sims.txt`): read lane 10 pass 2 skip (08:12; hbf_rd_lane_ctl changed 18:48), flash end 6 of 6 (17:41; npu_host_rx changed 21:31), link end 33 of 33 functions and 12 of 12 rates (219.4 GB/s; before the event and register ports were added). The owner of the link has run npu_host in its final state against the base die: 36 of 36 (21:45).
**Attention tile (new files)**: 18 of 18 at 8 rows (21:46). 16 rows with two result ports: the first 8 of 18 passed, none failed, then ended by order at 22:50 during the ninth (reset_in_the_middle). 32 rows and 128 rows: never run with the new files (at 128 rows the lint alone took 3.3 GB). The first version failed 16 of 18, because jobs offered right after the reset were swallowed; now the head takes nothing for six cycles after its reset.
**NOT proven**: no netlist test, no rule check, no three-corner timing for any block of mine. Four reading checks (`lay/runs/<run>.read`) ended without a result; no difference was found, they never ran: npu_disp (the bench tb/engine/tb_engine.sv looks into the block in lines 156 and 175, `dut.u_disp.u_dispatch`, `cfg_lines`; put these lines under `ifndef NETLISTS`), and three because of the checking step `lay/flow/gate_test.py`: weight_stage_ctl (the compiler was killed at the job's memory limit while it built the bench with random inputs), npu_spine (the RTL beside the design as read is built without the switch NPU_KIT_CELLS, so its blocks `r[i].u_leaf` do not exist), fp8_row_core (its own sub-modules, kept as modules by SYNTH_KEEP_MODULES, are taken for kit cells without a model; an earlier run of the check, 20:56, compared 67 registers over 1.1 M clocks without a difference, with 2 of 18 tests passed because of the fault of the attention tile that is repaired since). Link end works only with our own base die's sender frame (assumption). HBM4 PHY size 8 x 2.5 mm assumed. Clock tree of the die over 16 strips not designed. No layout prepared for the HBM controller (hbm_ctrl, 11,745 um2 after synthesis). Gearbox, HBM ports, mesh and vector tile exist only as outlines.

**Measured, needed for the next steps**: clock pin to registers (TT, estimated wires): npu_act_seg middle 425 (393 to 516), its memories 392; swiglu_lane 142; fp8_row_core 131. Spine: arrivals 759 to 2,003 ps TT, 951 to 3,036 SS, 631 to 1,434 FF; ticks deviate -196 to +204 ps from the plan (to be removed with `spine_model.py ... fix`). Long repeater lines scale 1.20 to 1.35 from TT to SS, cells 1.52. Two equal ticks at TT, one behind a line and one behind delay cells, are 110 ps apart at SS.

## 3. Next steps in order

Queue command for any block: `bash lay/npu/queue.sh <block>` (adds it with the right clock depth and memory; `FRESH=1` throws the old result away, `PRIO=84 FREE=1` = out of turn).
1. Attention tile tests: `python tb/attn/run.py tile ROWS=16 NR=8 YF_LG=4 BANK_LG=6` (more than 64 minutes here at one job on the crowded machine), then `ROWS=32 NR=16 YF_LG=5 BANK_LG=6`. Passed: 18 of 18. Then `python tb/attn/run.py perf ROWS=128 BANK_LG=6` on a machine with 8 GB free.
2. First repair the hold of the memories in npu_hbm_end and npu_edge_a and the two cells of npu_rd_lane (section 2), then add them again. Before npu_edge_b, npu_mid_core and attn_group are ROUTED add them again with the finished macros: `FRESH=1 bash lay/npu/queue.sh npu_edge_b npu_mid_core attn_group` (now they stand there with `OUTL=1`, outlines made by `lay/npu/quick_macro.sh` from the macros' clock tree stage). Then let the queue route: npu_act_seg (announced 2,400 MB), fp8_row_core, swiglu_lane, weight_stage_ctl, eng_reduce, router_top4, block_topk, then the level-2 cores. Judge each with `lay.py check <run>`: 0 routing violations, set-up 0 or better with 200 ps for the neighbour at TT, hold in TT, SS and FF, rule check, netlist test.
3. After each core's clock tree measure its depth: `lay/npu/sta.sh <run> 4_1_cts 'source /t/depth.tcl'` (1 minute, 1 GB). When it is not 425, change IO_LATENCY in queue.sh and the depth in `joints.py` and add the core again.
4. Strip: `python3 lay/npu/joints.py places`; `python3 lay/npu/spine_model.py lay/npu/try/npu_spine_asap7_1000_cg again fix`; `FRESH=1 bash lay/npu/queue.sh npu_spine`. Before it: the FP4 tile's groups now start at 3.024 instead of 2.976, so run joints again.
5. Attention tile: trial of attn_turn (`python3 lay/npu/try.py attn_turn_asap7_1000_cg finish`, 1 GB), outlines of attn_group and attn_head (`lay/npu/outline.py`, add them to its table TREE), trial of attn_tile with outlines, then the queue.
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
