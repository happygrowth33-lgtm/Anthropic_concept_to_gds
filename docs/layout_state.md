# Layout of every block: stage reached and violations

State of 25 December 2026, 23:35 UTC. 7 nm (ASAP7, a predictive kit that nobody can manufacture). Made by `tools/block_status/stages.py` and `layout_state.py` from the files of the layout queue.

**7 blocks are accepted**: every check of [HANDOVER.md](../HANDOVER.md), section 4, has passed. 3 more have been routed without a violation and still have to be checked. All others have at least their cells placed.
**Not begun:** the attention tile as a whole, and both dies as finished layouts. The UCIe PHY is put aside, HBM4 and flash dies are models.

- Stages, in this order: placed, clock tree, global routing, detailed routing, routed, accepted.
- **Violations** are those of the stage that is named, counted by OpenROAD in the typical corner against the clock that the run aims at (900 to 1,000 ps in most cases), paths to the pins with their share for the neighbour included. Before the routing they are normal; the later steps repair most of them.
- **Clock**: finished blocks: from the extracted wires, typical / slow corner. Others: estimate from the stage reached (≈, typical corner, register to register).


## Base die, one channel (16 of them)

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| `ucie_adapter_wrap` | UCIe adapter: CRC, repeat, start of the link | clock tree | 60,426 | 16 | ≈ 1,064 | 44 slow edges | `ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard` |
| `hbf_link_dev` | AXI over UCIe, side of the flash | clock tree | 124,097 | 57 | ≈ 1,048 | 2 slow edges | `hbf_link_dev_asap7_1000_RX_W168_cg_d19` |
| `hbf_route` | sends every read to one of four directions | clock tree | 72,683 |  | ≈ 1,131 | none | `hbf_route_asap7_900_cg_hard` |
| `hbf_rd_core` | reads: four ports, four directions, four decoders, page buffers | clock tree | 157,703 | 56 | ≈ 1,015 | 7 slow edges | `hbf_rd_core_asap7_1000_cg_c3` |
| `hbf_wr_ctl` | collects writes to whole pages | **accepted** | 22,927 | 13 | 1,164 / 793 | 0 routing violations; 1 slow edge | `hbf_wr_ctl_asap7_1000_cg_v2_e1` |
| `hbf_dat` | wires and codes towards the flash dies | clock tree | 98,004 | 11 | ≈ 1,080 | 415 slow edges; 2 loads too large | `hbf_dat_asap7_1000_cg_v4` |
| `hbf_blk` | tables of blocks: spares, wear, counters | **accepted** | 30,293 | 15 | 1,094 / 738 | 0 routing violations | `hbf_blk_asap7_1000_cg_v3` |
| `hbf_mgt` | refresh, heat control, error log | clock tree | 30,956 | 1 | ≈ 1,199 | none | `hbf_mgt_asap7_900_cg_hard` |
| `hbf_boot` | start-up, saved tables, orderly stop | clock tree | 40,379 |  | ≈ 1,000 | set-up -82 ps in 2 paths | `hbf_boot_asap7_900_cg_hard` |
| `hbf_cmd` | commands to the flash dies | global routing | 15,546 |  | ≈ 1,651 | none | `hbf_cmd_asap7_900_cg` |
| `hbf_sbreg` | registers over the sideband | in detailed routing | 6,861 |  | ≈ 1,631 | 61 routing violations after pass 2, router still at work | `hbf_sbreg_asap7_900_cg` |
| `hbf_base_die_ch` | whole strip of one channel, blocks as macros (trial t5) | clock tree | 75,346 | 9 | ≈ 864 | set-up -137 ps in 6 paths | `hbf_base_die_ch_asap7_1000_STAGES0_t5` |

## Base die, inside the read core and the data path

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| `hbf_rd_port` | one AXI port of the reads | **accepted** | 42,707 |  | 1,103 / 734 | 0 routing violations | `hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3` |
| `hbf_rd_dir` | one direction: order of senses and buffers | **accepted** | 28,098 |  | 1,203 / 793 | 0 routing violations | `hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3` |
| `hbf_ecc_dec` | decoder: repairs 6 wrong cells in 576 | **accepted** | 83,780 |  | 1,039 / 690 | 0 routing violations | `hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2` |
| `hbf_wr_dir` | one direction of the writes, with coder | **accepted** | 41,558 |  | 1,261 / 841 | 0 routing violations | `hbf_wr_dir_asap7_900_cg_hard_v4` |
| `hbf_sync_all` | crossings between clocks | **accepted** | 1,374 |  | 3,270 / 2,226 | 0 routing violations | `hbf_sync_all_asap7_900` |

## Base die, level of the die

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| `hbf_die_band (even)` | link pins and strips of even channels | routed | 54,222 |  | ≈ 1,125 | 0 routing violations | `hbf_die_band_asap7_1000_ODD0_hard_v2` |
| `hbf_die_band (odd)` | link pins and strips of odd channels | clock tree | 53,963 |  | ≈ 1,027 | none | `hbf_die_band_asap7_1000_ODD1_hard` |
| `hbf_die_pins` | pins of the die, clock and test inputs | global routing | 43,000 |  | ≈ 982 | set-up -11 ps in 2 paths | `hbf_die_pins_asap7_1000_cg_hard` |
| `hbf_die_aon` | always on: resets, power-up, watch | global routing | 17,229 |  | ≈ 1,140 | none | `hbf_die_aon_asap7_5000_cg_hard` |
| `hbf_base_die_fdi` | gate between link and adapter during resets | routed | 170 |  | 4,123 / 2,713 | 0 routing violations | `hbf_base_die_fdi_asap7_900_cg` |

## NPU, one flash channel (64 of them)

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| `npu_link_host` | AXI over UCIe, side of the NPU | clock tree | 71,237 |  | ≈ 1,054 | set-up -5 ps in 2 paths; 282 slow edges | `npu_link_host_asap7_1000_cg` |
| `hbf_sbreg_host` | registers over the sideband, side of the NPU | routed | 5,434 |  | 1,313 / 0 | 0 routing violations | `hbf_sbreg_host_asap7_900_cg` |
| `npu_rd_lane` | one lane of the flash reader | placed | 42,317 | 4 | ≈ 915 | clock step stopped | `npu_rd_lane_asap7_1000_cg` |
| `npu_flash_end` | end of the flash: four lanes and the link | clock tree | 39,718 | 6 | ≈ 1,229 | set-up -421 ps in 4,236 paths | `npu_flash_end_asap7_1000_cg` |
| `npu_hbm_end` | end of the HBM: staging of the experts | placed | 14,743 | 24 | ≈ 1,362 | clock step stopped | `npu_hbm_end_asap7_1000_cg` |
| `weight_stage_ctl` | control of the staging | clock tree | 83,132 |  | ≈ 1,092 | 25 slow edges | `weight_stage_ctl_asap7_900_cg_hard` |
| `npu_mid_core` | middle of the strip: lists of experts | clock tree | 74,023 | 5 | ≈ 949 | set-up -144 ps in 342 paths; 288 slow edges; 1 loads too large | `npu_mid_core_asap7_1000_cg` |
| `npu_disp` | hands the activations out | clock tree | 27,812 | 7 | ≈ 1,174 | 130 slow edges | `npu_disp_asap7_1000_cg` |
| `npu_edge_a` | edge A of a tile: sums per token | placed | 31,776 | 31 | ≈ 1,321 | clock step stopped | `npu_edge_a_asap7_1000_cg` |
| `npu_edge_b` | edge B of a tile: sums per token | clock tree | 51,320 | 36 | ≈ 1,045 | set-up -517 ps in 20 paths; 35 slow edges; 2 loads too large | `npu_edge_b_asap7_1000_cg` |
| `npu_act_seg` | activations beside eight FP4 rows | clock tree | 66,317 | 32 | ≈ 1,611 | 17 slow edges | `npu_act_seg_asap7_1000_cg` |
| `npu_spine` | wires along the strip | clock tree | 48,758 |  | ≈ 10,890 | none | `npu_spine_asap7_1000_cg` |
| `npu_strip` | whole strip of one flash channel, blocks as macros | clock tree |  |  |  | no result after its clock tree stored | `npu_strip_asap7_1000_cg` |

## NPU, FP4 tile and helpers

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| `pe_row_fp4` | one row: a weight times 32 tokens | clock tree | 38,151 |  | ≈ 1,228 | 116 slow edges; 1 loads too large | `pe_row_fp4_asap7_800_cg_hard_v2` |
| `pe_group_fp4` | 32 rows with their wires | trial only |  |  |  | no result after its clock tree stored | trials outside the queue, [npu](handover/npu.md) |
| `mac_tile_fp4_core` | tile: four lanes of 32 rows | trial only |  |  |  | no result after its clock tree stored | trials outside the queue, [npu](handover/npu.md) |
| `swiglu_lane` | SwiGLU and conversion, one lane | clock tree | 23,702 |  | ≈ 1,122 | none | `swiglu_lane_asap7_900_cg_hard` |
| `eng_reduce` | sum over the channels | clock tree | 35,497 |  | ≈ 1,237 | none | `eng_reduce_asap7_900_cg_hard` |
| `router_top4` | picks the experts of a token | clock tree | 41,788 |  | ≈ 1,098 | none | `router_top4_asap7_900_cg_hard` |
| `block_topk` | picks the blocks of the attention | clock tree | 75,555 |  | ≈ 1,174 | none | `block_topk_asap7_900_cg_hard` |
| `norm_rope_unit` | normalization and position code | clock tree | 92,791 | 5 | ≈ 990 | 12 slow edges | `norm_rope_unit_asap7_1000_cg` |

## NPU, attention tile

| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |
|---|---|---|---|---|---|---|---|
| `fp8_row_core` | one FP8 row | clock tree | 27,461 |  | ≈ 1,068 | set-up -19 ps in 14 paths; 34 slow edges | `fp8_row_core_asap7_900_cg_hard` |
| `attn_group` | group of FP8 rows | clock tree | 73,915 | 72 | ≈ 1,010 | set-up -100 ps in 116 paths; 13 slow edges | `attn_group_asap7_1000_cg` |
| `attn_head` | head of the tile: conversion, output | clock tree | 78,933 | 67 | ≈ 1,037 | none | `attn_head_asap7_1000_cg` |
| `attn_turn` | turning point of the wires | clock tree | 7,765 |  | ≈ 2,405 | set-up -288 ps in 1,493 paths | `attn_turn_asap7_1000_cg` |
| `attn_trunk` | trunk of wires, part 1 | clock tree | 2,185 |  | ≈ 3,926 | none | `attn_trunk_asap7_1000_cg` |
| `attn_spine` | trunk of wires, part 2 | clock tree | 8,249 |  | ≈ 435 | none | `attn_spine_asap7_1000_cg` |
