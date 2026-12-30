# GDS files

## Finished blocks

The [sign-off record](../flow/plan/judged.md) lists the accepted layouts, margins and exceptions under the [project criteria](../HANDOVER.md). Each has a picture of the same name (`.png`), and its LEF, its Liberty files and its finished netlist (`_gl.v.gz`) are in `views/`.

| File | Block | Size | Clock, typical / slow corner |
|---|---|---|---|
| `hbf_blk_7nm_asap7.gds.gz` | Block management, 15 memories | 146.9 × 518.4 µm | 1,094 / 738 MHz |
| `hbf_wr_ctl_7nm_asap7.gds.gz` | Write path, control, 13 memories | 190.1 × 241.9 µm | 1,164 / 793 MHz |
| `hbf_wr_dir_7nm_asap7.gds.gz` | Pages that wait for their program | 130.9 × 70.2 µm | 1,261 / 841 MHz |
| `hbf_rd_port_7nm_asap7.gds.gz` | AXI read port | 105.8 × 86.4 µm | 1,103 / 734 MHz |
| `hbf_rd_dir_7nm_asap7.gds.gz` | Directory of a quarter of the planes | 86.4 × 86.4 µm | 1,203 / 793 MHz |
| `hbf_ecc_dec_7nm_asap7.gds.gz` | Decoder; 426 of its 26,709 functions are not proved equal to the RTL | 105.8 × 237.6 µm | 1,039 / 690 MHz |
| `hbf_sync_all_7nm_asap7.gds.gz` | Every kind of clock crossing once (test piece, not a part of the die) | 21.7 × 21.7 µm | 3,270 / 2,226 MHz |
| `hbf_cmd_7nm_asap7.gds.gz` | Command unit, the only one that talks to the flash dies | 88.8 × 88.8 µm | 1,826 / 1,188 MHz |
| `hbf_mgt_7nm_asap7.gds.gz` | Registers, ADMIN commands, log and heat control of a flash channel, 1 memory. Routed by another agent (commit adeb909), 54 supply straps made longer since | 146.9 × 95.0 µm | 1,204 / 795 MHz |
| `hbf_die_aon_7nm_asap7.gds.gz` | Always-on part: resets and registers; its clock is 200 MHz | 30.2 × 198.7 µm | 1,147 / 773 MHz |
| `hbf_base_die_fdi_7nm_asap7.gds.gz` | Keeps the link alive while the adapter is reset | 9.4 × 9.4 µm | 4,123 / 2,713 MHz |
| `hbf_sbreg_host_7nm_asap7.gds.gz` | Registers over the sideband, at the NPU's end of the link | 42.6 × 42.6 µm | 1,313 / 870 MHz |
| `hbf_sbreg_7nm_asap7.gds.gz` | Registers over the sideband, at the flash end of the link | 45.2 × 45.2 µm | 1,626 / 1,099 MHz |
| `hbf_boot_7nm_asap7.gds.gz` | Start-up, search for bad blocks, saved tables, orderly stop. Routed by another agent (commit fc1516a) | 146.9 × 164.2 µm | 1,014 / 669 MHz |
| `hbf_die_pins_7nm_asap7.gds.gz` | Registers on the way to the flash dies, 128 of these macros on a base die. Routed by another agent (commit fc1516a), 118 pieces of supply strap added since | 321.8 × 604.8 µm | 1,003 / 869 MHz, pin to pin |
| `swiglu_lane_7nm_asap7.gds.gz` | NPU: SwiGLU, one lane | 93.3 × 60.5 µm | 1,124 / 748 MHz |
| `fp8_row_core_7nm_asap7.gds.gz` | NPU: one row of the FP8 attention tile | 90.7 × 63.5 µm | 1,090 / 720 MHz |
| `router_top4_7nm_asap7.gds.gz` | NPU: which four experts a token goes to, with what weight. Routed by another agent (commit ebc5aec) | 98.9 × 98.3 µm | 1,121 / 746 MHz |
| `eng_reduce_7nm_asap7.gds.gz` | NPU: sum over the experts of a token. Made by another agent (commit 5c7ac70) | 94.6 × 94.6 µm | 1,249 / 830 MHz |
| `block_topk_7nm_asap7.gds.gz` | NPU: best blocks of a query token for the attention. Routed by another agent (commit 53ec802) | 132.6 × 132.3 µm | 1,186 / 783 MHz |
| `npu_disp_7nm_asap7.gds.gz` | NPU: dispatcher and the lists of the layers, 7 memories. Routed by another agent (commit 6f5e069), two supply straps made longer since | 276.5 × 165.9 µm | 1,139 / 779 MHz |
| `npu_link_host_7nm_asap7.gds.gz` | NPU host side of the AXI link over UCIe, including pin budgets | 641.952 × 138.24 µm | 990 / 744 MHz |
| `weight_stage_ctl_7nm_asap7.gds.gz` | HBM weight staging, [ten-buffer revision](../results/layout_trials/weight_stage_ctl_repair/README.md) | 194.4 × 99.36 µm | 972 / 695 MHz with own pin budgets, +16.0 ps at 1 GHz under the project rule |
| `npu_rd_lane_7nm_asap7.gds.gz` | NPU read lane, four SRAM outlines, [R2 checks](../results/layout_trials/npu_rd_lane_timing/README.md) | 158.976 × 1,021.248 µm | 1,002 / 663 MHz with pins |
| `npu_hbm_end_7nm_asap7.gds.gz` | NPU HBM interface with 24 SRAM outlines, [two banks moved](../results/layout_trials/npu_hbm_end_access/README.md) | 243.648 × 64.8 µm | 1,186 / 944 MHz with pins. SS internal setup −33.2 ps at 1 GHz |
| `npu_spine_7nm_asap7.gds.gz` | NPU strip clock and reset, [provisional child delays](../results/layout_trials/npu_spine_depth/README.md) | 5.184 × 6,594.864 µm | tested at 1 GHz |
| `hbf_link_dev_7nm_asap7.gds.gz` | AXI over UCIe on the base die. The repaired clock tree drives 57 RAM outlines. Five signal transitions exceed the TT limit by up to 4% | 627.264 × 293.760 µm | 1,002 / 748 MHz at pins |
| `hbf_route_7nm_asap7.gds.gz` | Sends what arrives to the read path, the write path or the registers. Routed by another agent (commit 36d2d62) | 627.3 × 45.4 µm | 1,027 / 709 MHz |
| `pe_row_fp4_7nm_asap7.gds.gz` | NPU: one row of the FP4 tile, 128 multipliers. Routed by another agent (commit 95974aa) | 92.0 × 91.8 µm | 1,247 / 828 MHz |
| `attn_head_7nm_asap7.gds.gz` | NPU: head of the attention tile (sequence, key/value buffer, dividers), 67 memories, two result ports; with the eight that the tile needs for its full speed it will be laid out once more, if the owner decides for eight. Routed by another agent (commit b243d4a), its checks repeated by a second party | 285.1 × 175.0 µm | 1,041 / 700 MHz |
| `norm_rope_unit_7nm_asap7.gds.gz` | NPU: norms and positions, 5 memories. Routed by another agent (commit 29a75d0); its checks have not been repeated yet | 285.1 × 238.5 µm | 1,003 / 658 MHz |
| `attn_spine_7nm_asap7.gds.gz` | NPU: repeaters for clock and reset between two groups of the attention tile. Routed by another agent (commit 9781855) | 5.2 × 1,111.1 µm | no clock of its own |
| `attn_turn_7nm_asap7.gds.gz` | NPU: turns the buses of the attention tile from one column to the next. Routed by another agent (commit 8c156e3), its supply grid repaired since | 391.4 × 70.8 µm | no clock of its own |
| `pe_group_fp4_7nm_asap7.gds.gz` | NPU FP4 group v2 with 32 row macros. Hold margin at FF is 11.3 ps | 389.232 × 743.040 µm | 1,335 / 1,084 MHz at pins |
| `router_unit_7nm_asap7.gds.gz` | NPU expert router, five memories. Eight delay cells restored +8.7 ps fast hold | 248.832 × 228.096 µm | 1,060 / 708 MHz at pins |
| `attn_trunk_7nm_asap7.gds.gz` | Attention trunk v2 for two result ports, 53 remote result wires | 1,880.928 × 8.640 µm | +228.2 ps setup to the head at 1 GHz. Check reset release at tile level |
| `ucie_adapter_wrap_7nm_asap7.gds.gz` | UCIe adapter, 16 retry memories. Both equivalence checks passed. See [timer tests](../docs/handover/waiting.md) | 435.456 × 86.400 µm | 1,012 / 681 MHz |
| `hbf_die_band_odd_7nm_asap7.gds.gz` | PHY to strips on odd channels, 53 ps worst output edge at 30 fF | 1,296.0 × 198.72 µm | Pin-to-pin setup +121.2 / -98.2 ps |
| `hbf_die_band_even_7nm_asap7.gds.gz` | PHY to strips on even channels, 245 ps worst output edge at 30 fF | 1,296.0 × 198.72 µm | Pin-to-pin setup +125.7 / -40.4 ps |
| `hbf_base_die_drawing_7nm_asap7.gds.gz` | **Drawing** of the whole base die: pins, supplies and every block in its place, with the real wires of those that are routed. Not a finished layout | 11 × 16 mm | |

## Wires drawn by a script, blocks inside as outlines

Another agent joined finished outlines on 26 December (commit 8df81cc). The files hold the wires between the blocks and the power grid above them; inside a block they are empty. Their connections were checked against the netlist ([attn_tile](../results/layout_runs/attn_tile_asap7_1000_cg.check/connect.json), [npu_channel](../results/layout_runs/npu_channel_asap7_1000_cg.check/connect.json)). Their timing was not: the reports see the reset wire alone.

| File | Block | Size | State |
|---|---|---|---|
| `attn_tile_7nm_asap7.gds.gz` | NPU: whole FP8 attention tile, 34 blocks | 1,880.9 × 1,266.6 µm | Signals and pins without a fault. VDD and VSS lie in four pieces each; the level above has to join them |
| `npu_channel_7nm_asap7.gds.gz` | NPU: everything for one flash channel, 2 blocks | 649.7 × 7,945.4 µm | No fault |

The memories are outlines: the open kit has no memory with real cells. All other blocks, their state and pictures: [docs/layout_state.md](../docs/layout_state.md). Databases of every block, also of those that wait for their routing, are in the branch `layout-databases`.

## NPU and first versions

| File | Block | Process | Size |
|---|---|---|---|
| `pe_group_fp4_v1_7nm_asap7.gds.gz` | Original 32-row FP4 group, built from the row macro below | ASAP7 | 389.2 × 743.0 µm |
| `pe_row_fp4_macro_7nm_asap7.gds.gz` | FP4 compute row (128 FP4) as a hard macro with clock gating, `rtl/pe_row_fp4.sv` | ASAP7 | 92.0 × 91.8 µm |
| `fp8_row_7nm_asap7.gds.gz` | FP8 row of the attention tile (64 multipliers), `rtl/attn/fp8_row_core.sv` holds its circuits today | ASAP7 | 79.3 × 79.3 µm |
| `pe_row_fp4_2nm_gt2n.gds.gz` | as above | GT2N | 57.5 × 57.5 µm |
| `pe_row_7nm_asap7.gds.gz` | MAC row (64 INT8 or 128 INT4) | ASAP7 | 84.3 × 84.3 µm |
| `pe_row_3nm_gt3.gds.gz` | as above | GT3 | 54.65 × 54.65 µm |
| `pe_row_2nm_gt2n.gds.gz` | as above | GT2N | 54.65 × 54.65 µm |
| `bch_enc_7nm_asap7.gds.gz` | BCH(576,512) encoder with clock gates, `rtl/hbf_ecc/bch_enc.sv` as it is today. Made by the outside review | ASAP7 | 53.9 × 53.9 µm |
| `hbf_rd_lane_7nm_asap7.gds.gz` | HBF read lane as it was on 25 December, 05:34 UTC (commit 7d29c18). Made by the outside review; since then the lane has been cut into control and data path | ASAP7 | 81.4 × 81.4 µm |
| `hbf_rd_lane_2nm_gt2n.gds.gz` | HBF read lane; older than the RTL, which was changed on 25 December | GT2N | 51.8 × 51.8 µm |

- KLayout opens the files directly. The names of the 7 nm layers are not in this repository. They are in a file inside the container `openroad/orfs`: `/OpenROAD-flow-scripts/flow/platforms/asap7/KLayout/asap7.lyp`.
- All three processes are **predictive PDKs for research that cannot be manufactured**. The router reports no violation in any of them. The separate design rule check (KLayout) for 7 nm does not come out at 0 (`bch_enc`: 9,375 markers, `pe_row`: 17,861, `pe_row_fp4`: 21,638, [report](../results/layout/pe_row_fp4_drc.json))
  and has not been run on the original `pe_group_fp4` v1, `pe_row_fp4_macro`, `fp8_row` and the read lane above. For 3 nm and 2 nm there is no public rule file.
- **Corrected on 25 December 2026, 14:00 UTC.** The first versions of these files marked the pins but did not draw their metal (only datatype 251 of the layer). It is drawn now, in all ten files of that time. Nothing else changed.
  The two files of the outside review had the same gap and were corrected in the same way when they were merged on 26 December (1,128 and 2,288 pin shapes; the review's own files are in its commits up to a250f24). `python3 flow/pin_gaps.py gds/*.gds.gz` finds such gaps.
- The original group of 32 rows (v1) misses 13 ps of hold in the fast corner. Its reports are in `results/layout/`. The voltage drop in `results/layout/pe_group_fp4_report.txt` was calculated with 1.06 mW, the glue logic alone. With the 787 mW of the whole group it is 5.1 mV on VDD and 5.4 mV on VSS, 1.5 % of the supply (`lay/sign/ir/old_group/drop_1.json`).
- The standard cells in the layouts belong to these PDKs and are under the BSD-3 license (`LICENSE.*`).
