# Layout of every block: stage reached and violations

State of 27 December 2026, 02:28 UTC. 7 nm (ASAP7, a predictive kit that nobody can manufacture). Made by `tools/block_status/stages.py` and `layout_state.py` from the files of the layout queue.

**29 accepted layouts** include 28 blocks and one test piece (`hbf_sync_all`). Another 2 have completed routing and need more work. See [the sign-off record](../flow/plan/judged.md) for timing margins, warnings and proofs. The exception for `hbf_ecc_dec` covers 426 of 26,709 functions without a completed RTL proof ([HANDOVER.md](../HANDOVER.md), section 6).
**Not begun:** both dies as finished layouts. The UCIe PHY is put aside, HBM4 and flash dies are models.

- Stages, in this order: placed, clock tree, global routing, detailed routing, routed, accepted. "Wires drawn": a script has drawn the wires between finished outlines instead of the router; "floorplan": macros, power grid and pins have their places.
- **Twenty-one blocks were brought to their stage by another agent** on 26 December 2026, 02:32 to 13:25 UTC (commits 8df81cc, a8b6a1c, 0c6bf9b, adeb909, 5c7ac70, 6f5e069, ebc5aec, fc1516a, 53ec802, b243d4a, 29a75d0, 9781855, 8c156e3, 95974aa and 36d2d62): `npu_channel`, `attn_tile`, `hbm_ctrl_ram`, `router_unit`, `mac_tile_fp4_core`, `npu_rd_lane`, `npu_hbm_end`, `npu_edge_a`, `hbf_mgt`, `eng_reduce`, `npu_disp`, `router_top4`, `hbf_boot`, `hbf_die_pins`, `block_topk`, `attn_head`, `norm_rope_unit`, `attn_spine`, `attn_turn`, `pe_row_fp4`, `hbf_route`. Files and reports of `attn_tile` and `npu_channel` are in `gds/` and `results/layout_runs/`. The files were read once more here: the same shapes as in the reports, no signal touches a supply. The reports on their clock saw the reset wire alone, so the times between their blocks are not known. `hbm_ctrl_ram` and `router_unit` stand here as reported: their runs are not in the repository, nobody has repeated them, and their pictures show the places of their macros only. The other seventeen have their reports in `results/layout_runs/` and their databases in the branch `layout-databases`.
- **`hbf_mgt` and `npu_disp` were repaired after their routing**: 54 and 2 straps of their supply grids ended too early (rule V5.M5.EN.1 of the kit). They were made 12 nm longer in the finished layouts, no cell and no signal has moved, and every check was run again. Eight layouts that wait for their routing have the same fault in 1,211 places; [HANDOVER.md](../HANDOVER.md), section 4, step 3, names them and the command that cures it.
- **`attn_turn` was repaired after its routing**, too: 23,569 pieces of its supply grid on M4 stood across their direction (rule V3.M4.AUX.2 of the kit), because its grid file did not name the step that turns them. No cell and no signal has moved, and every check was run again.
- **`hbf_die_pins` was repaired after its routing**, too: 118 more pieces of supply strap at its upper edge, where the supplies lost 72 mV (28 now, 35 are allowed). No cell and no signal has moved, and every check was run again.
- **Violations** are those of the stage that is named, counted by OpenROAD in the typical corner against the clock that the run aims at (900 to 1,000 ps in most cases), paths to the pins with their share for the neighbour included. Before the routing they are normal; the later steps repair most of them. "Output pins too slow with the wire of the neighbour": with 30 fF behind the pin the edge takes more than the 320 ps at which the library ends. This is named where blocks touch and nothing fits in between; [results/layout_edges.txt](../results/layout_edges.txt) has it for all others, too.
- **Clock**: finished blocks: from the extracted wires, typical / slow corner. Others: estimate from the stage reached (≈, typical corner, register to register).

**One channel of the base die, every block in its place**

![One channel of the base die, every block in its place](img/layouts/01_channel.png)

**One flash channel of the NPU, every block in its place**

![One flash channel of the NPU, every block in its place](img/layouts/02_npu_strip.png)

**Base die, drawn on 26 December at 00:10 UTC; the tables below have the present stages**

![Base die, drawn on 26 December at 00:10 UTC; the tables below have the present stages](img/layouts/03_die.png)

**Compute die (NPU)**

![Compute die (NPU)](img/layouts/04_npu_die.png)


## Base die, one channel (16 of them)

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| [`ucie_adapter_wrap`](img/layouts/ucie_adapter_wrap.png) | UCIe adapter: CRC, repeat, start of the link | clock tree | 60,426 | 16 | ≈ 1,066 | 44 slow edges; 9 of 4,476 output pins too slow with the wire of the neighbour | `ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard` |
| [`hbf_link_dev`](img/layouts/hbf_link_dev.png) | AXI over UCIe, side of the flash | **accepted** | 127,542 | 57 | 1,002 / 748 | 0 routing violations; 5 slow edges | `hbf_link_dev_asap7_1000_RX_W168_cg_d19_e1` |
| [`hbf_route`](img/layouts/hbf_route.png) | sends what arrives to the read path, the write path or the registers | **accepted** | 75,395 |  | 1,027 / 709 | 0 routing violations; 7 slow edges | `hbf_route_asap7_900_cg_hard` |
| [`hbf_rd_core`](img/layouts/hbf_rd_core_c3.png) | read path: ports, directories, decoders and 44 memories for the pages | clock tree | 157,703 | 56 | ≈ 1,017 | 7 slow edges | `hbf_rd_core_asap7_1000_cg_c3` |
| [`hbf_wr_ctl`](img/layouts/hbf_wr_ctl.png) | write path, the host's half: commands, waiting pages, answers | **accepted** | 22,927 | 13 | 1,164 / 793 | 0 routing violations; 1 slow edge | `hbf_wr_ctl_asap7_1000_cg_v2_e1` |
| [`hbf_dat`](img/layouts/hbf_dat.png) | write data, encoders and the arbiter at the flash dies | clock tree | 98,004 | 11 | ≈ 1,082 | global routing: 398 places without room for all wires; 415 slow edges; 2 loads too large | `hbf_dat_asap7_1000_cg_v4` |
| [`hbf_blk`](img/layouts/hbf_blk.png) | tables of blocks: spares, wear, counters | **accepted** | 30,293 | 15 | 1,094 / 738 | 0 routing violations | `hbf_blk_asap7_1000_cg_v3` |
| [`hbf_mgt`](img/layouts/hbf_mgt.png) | registers, ADMIN commands, log, heat control | **accepted** | 31,568 | 1 | 1,204 / 795 | 0 routing violations | `hbf_mgt_asap7_900_cg_hard_e1` |
| [`hbf_boot`](img/layouts/hbf_boot.png) | start-up, saved tables, orderly stop | **accepted** | 40,715 |  | 1,014 / 669 | 0 routing violations | `hbf_boot_asap7_900_cg_hard` |
| [`hbf_cmd`](img/layouts/hbf_cmd.png) | the only one that talks to the flash dies | **accepted** | 15,546 |  | 1,826 / 1,188 | 0 routing violations | `hbf_cmd_asap7_900_cg` |
| [`hbf_sbreg`](img/layouts/hbf_sbreg.png) | registers of a channel through the sideband of the link | **accepted** | 6,861 |  | 1,626 / 1,099 | 0 routing violations | `hbf_sbreg_asap7_900_cg` |
| [`hbf_base_die_ch`](img/layouts/hbf_base_die_ch.png) | whole strip of one channel, blocks as macros (trial t5) | clock tree | 75,346 | 9 | ≈ 865 | set-up -137 ps in 6 paths; 8 of 4,577 output pins too slow with the wire of the neighbour | `hbf_base_die_ch_asap7_1000_STAGES0_t5` |

## Base die, inside the read core and the data path

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| [`hbf_rd_port`](img/layouts/hbf_rd_port.png) | one of four AXI read ports | **accepted** | 42,707 |  | 1,103 / 734 | 0 routing violations | `hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3` |
| [`hbf_rd_dir`](img/layouts/hbf_rd_dir.png) | directory of a quarter of the planes | **accepted** | 28,098 |  | 1,203 / 793 | 0 routing violations | `hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3` |
| [`hbf_ecc_dec`](img/layouts/hbf_ecc_dec.png) | decoder, repairs 6 wrong cells in 576 | **accepted** | 83,780 |  | 1,039 / 690 | 0 routing violations | `hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2` |
| [`hbf_wr_dir`](img/layouts/hbf_wr_dir.png) | pages that wait for their program | **accepted** | 41,558 |  | 1,261 / 841 | 0 routing violations | `hbf_wr_dir_asap7_900_cg_hard_v4` |
| [`hbf_sync_all`](img/layouts/hbf_sync_all.png) | every kind of clock crossing once: a test piece, not a part of the die | **accepted** | 1,374 |  | 3,270 / 2,226 | 0 routing violations | `hbf_sync_all_asap7_900` |

## Base die, level of the die

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| [`hbf_die_band (even)`](img/layouts/hbf_die_band0.png) | wires between PHY and strips, even channels | routed | 54,222 |  | ≈ 1,127 | 0 routing violations; set-up -308 ps at the pins; 3,191 of 9,093 output pins too slow with the wire of the neighbour | `hbf_die_band_asap7_1000_ODD0_hard_v2` |
| [`hbf_die_band (odd)`](img/layouts/hbf_die_band1.png) | wires between PHY and strips, odd channels | clock tree | 53,963 |  | ≈ 1,028 | 4,742 of 9,093 output pins too slow with the wire of the neighbour | `hbf_die_band_asap7_1000_ODD1_hard` |
| [`hbf_die_pins`](img/layouts/hbf_die_pins.png) | one step of the registers on the way to the vertical connections | **accepted** | 43,000 |  | 1,003 / 869 | 0 routing violations | `hbf_die_pins_asap7_1000_cg_hard_e1` |
| [`hbf_die_aon`](img/layouts/hbf_die_aon.png) | all that runs with the reference clock: resets, always-on registers | **accepted** | 17,244 |  | 1,147 / 773 | 0 routing violations; 1 of 250 output pins too slow with the wire of the neighbour | `hbf_die_aon_asap7_5000_cg_hard_e1` |
| [`hbf_base_die_fdi`](img/layouts/hbf_base_die_fdi.png) | keeps the link alive while the adapter is reset | **accepted** | 170 |  | 4,123 / 2,713 | 0 routing violations | `hbf_base_die_fdi_asap7_900_cg` |

## NPU, one flash channel (64 of them)

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| [`npu_link_host`](img/layouts/npu_link_host.png) | AXI over UCIe, side of the NPU | clock tree | 71,237 |  | ≈ 1,056 | set-up -5 ps in 2 paths; 282 slow edges | `npu_link_host_asap7_1000_cg` |
| [`hbf_sbreg_host`](img/layouts/hbf_sbreg_host.png) | registers over the sideband, side of the NPU | **accepted** | 5,434 |  | 1,313 / 870 | 0 routing violations | `hbf_sbreg_host_asap7_900_cg` |
| [`npu_rd_lane`](img/layouts/npu_rd_lane.png) | one of four read lanes with its page buffer of 256 KiB | clock tree | 49,150 | 4 | ≈ 916 | set-up -92 ps in 570 paths; 186 slow edges; 1 load too large | `npu_rd_lane_asap7_1000_cg` |
| [`npu_flash_end`](img/layouts/npu_flash_end.png) | flash end: adapter, link, registers, read lanes | clock tree | 39,718 | 6 | ≈ 1,231 | set-up -421 ps in 4,236 paths | `npu_flash_end_asap7_1000_cg` |
| [`npu_hbm_end`](img/layouts/npu_hbm_end.png) | end of the wires at the HBM port | clock tree | 26,389 | 24 | ≈ 1,426 | none | `npu_hbm_end_asap7_1000_cg` |
| [`weight_stage_ctl`](img/layouts/weight_stage_ctl.png) | control of the ring in HBM | clock tree | 83,132 |  | ≈ 1,094 | 25 slow edges | `weight_stage_ctl_asap7_900_cg_hard` |
| [`npu_mid_core`](img/layouts/npu_mid_core.png) | middle of the strip, between its two FP4 tiles | clock tree | 74,023 | 5 | ≈ 951 | set-up -144 ps in 342 paths; 288 slow edges; 1 load too large | `npu_mid_core_asap7_1000_cg` |
| [`npu_disp`](img/layouts/npu_disp.png) | dispatcher and the lists of the layers, one per stack | **accepted** | 27,891 | 7 | 1,139 / 779 | 0 routing violations | `npu_disp_asap7_1000_cg_e1` |
| [`npu_edge_a`](img/layouts/npu_edge_a.png) | memories and wires at the weight edge of tile A | clock tree | 43,526 | 31 | ≈ 1,479 | set-up -118 ps in 14 paths | `npu_edge_a_asap7_1000_cg` |
| [`npu_edge_b`](img/layouts/npu_edge_b.png) | memories and wires at the weight edge of tile B | clock tree | 51,320 | 36 | ≈ 1,047 | set-up -517 ps in 20 paths; 35 slow edges; 2 loads too large | `npu_edge_b_asap7_1000_cg` |
| [`npu_act_seg`](img/layouts/npu_act_seg.png) | activations of eight rows, and a step of the wires along the strip | clock tree | 66,317 | 32 | ≈ 1,614 | 17 slow edges | `npu_act_seg_asap7_1000_cg` |
| [`npu_spine`](img/layouts/npu_spine.png) | clock and reset from the middle of the strip to every block | clock tree | 48,758 |  |  | none | `npu_spine_asap7_1000_cg` |
| [`npu_strip`](img/layouts/npu_strip.png) | whole strip of one flash channel, blocks as macros | clock tree |  |  |  | no result after its clock tree stored | `npu_strip_asap7_1000_cg` |
| [`npu_channel`](img/layouts/npu_channel.png) | one complete flash channel: npu_strip and npu_flash_end | wires drawn | 0 | 2 |  | timing not evaluated; every connection and all 11,828 pins checked, no fault | `npu_channel_asap7_1000_cg` |

## NPU, FP4 tile and helpers

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| [`pe_row_fp4`](img/layouts/pe_row_fp4.png) | one row: a weight times 32 tokens | **accepted** | 38,452 |  | 1,247 / 828 | 0 routing violations | `pe_row_fp4_asap7_800_cg_hard_v2` |
| [`pe_group_fp4`](img/layouts/pe_group_fp4.png) | 32 rows with their wires | **accepted** | 22,125 | 32 | 1,832 / 1,237 | 0 routing violations | `pe_group_fp4_asap7_1000_v2` |
| [`mac_tile_fp4_core`](img/layouts/mac_tile_fp4_core.png) | tile: four lanes of 32 rows | clock tree | 55,315 | 4 | ≈ 1,109 | set-up -360 ps in 1,511 paths | `mac_tile_fp4_core_asap7_1000_ROWS32XA_W12` |
| [`swiglu_lane`](img/layouts/swiglu_lane.png) | SwiGLU and conversion, one lane | **accepted** | 23,706 |  | 1,124 / 748 | 0 routing violations | `swiglu_lane_asap7_900_cg_hard` |
| [`eng_reduce`](img/layouts/eng_reduce.png) | sum over the experts of a token | **accepted** | 35,510 |  | 1,249 / 830 | 0 routing violations | `eng_reduce_asap7_900_cg_hard` |
| [`router_top4`](img/layouts/router_top4.png) | which four experts a token goes to, with what weight | **accepted** | 41,810 |  | 1,121 / 746 | 0 routing violations | `router_top4_asap7_900_cg_hard` |
| [`block_topk`](img/layouts/block_topk.png) | best blocks of a query token for the attention | **accepted** | 75,599 |  | 1,186 / 783 | 0 routing violations | `block_topk_asap7_900_cg_hard` |
| [`norm_rope_unit`](img/layouts/norm_rope_unit.png) | norm and position code with its memories | **accepted** | 92,878 | 5 | 1,003 / 658 | 0 routing violations; 1 slow edge | `norm_rope_unit_asap7_1000_cg` |
| [`hbm_ctrl_ram`](img/layouts/hbm_ctrl_ram.png) | HBM4 channel controller with its 96 RAM macros | clock tree | 131,958 | 96 | ≈ 1,064 | 4 slow edges | `hbm_ctrl_ram_asap7_1000_cg` |
| [`router_unit`](img/layouts/router_unit.png) | router_top4 and expert_lists with five RAM macros | clock tree | 48,469 | 5 | ≈ 1,068 | 5 slow edges | `router_unit_asap7_1000_cg` |

## NPU, attention tile

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| [`fp8_row_core`](img/layouts/fp8_row_core.png) | one FP8 row | **accepted** | 27,576 |  | 1,090 / 720 | 0 routing violations | `fp8_row_core_asap7_900_cg_hard` |
| [`attn_group`](img/layouts/attn_group.png) | eight FP8 rows with their memories | clock tree | 73,915 | 72 | ≈ 1,012 | set-up -100 ps in 116 paths; 13 slow edges | `attn_group_asap7_1000_cg` |
| [`attn_head`](img/layouts/attn_head.png) | sequencer, key/value buffer, dividers of the tile | **accepted** | 79,004 | 67 | 1,041 / 700 | 0 routing violations | `attn_head_asap7_1000_cg` |
| [`attn_turn`](img/layouts/attn_turn.png) | turns the buses from one column to the next | **accepted** | 7,765 |  |  | 0 routing violations | `attn_turn_asap7_1000_cg_e1` |
| [`attn_trunk`](img/layouts/attn_trunk.png) | clock, reset and results along the upper edge | routed | 2,268 |  |  | 0 routing violations; all 53 result outputs are inverted: do not use this layout; set-up -364 ps at the pins; hold -329 ps at the pins; 3 slow edges | `attn_trunk_asap7_1000_cg` |
| [`attn_spine`](img/layouts/attn_spine.png) | clock and reset for two groups | **accepted** | 8,249 |  |  | 0 routing violations | `attn_spine_asap7_1000_cg` |
| [`attn_tile`](img/layouts/attn_tile.png) | whole FP8 attention tile (128 rows), blocks as macros | wires drawn | 0 | 34 |  | both supplies in four pieces, joined only by the level above; timing not evaluated | `attn_tile_asap7_1000_cg` |
