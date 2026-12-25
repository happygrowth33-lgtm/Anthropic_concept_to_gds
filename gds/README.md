# GDS files

## HBF base die, finished blocks

Every check has passed: 0 routing violations, set-up at 1 GHz in the typical corner, hold in three corners, connections, comparison with the RTL, voltage drop ([HANDOVER.md](../HANDOVER.md), section 4). Each has a picture of the same name (`.png`) and its LEF and Liberty files in `views/`.

| File | Block | Size | Clock, typical / slow corner |
|---|---|---|---|
| `hbf_blk_7nm_asap7.gds.gz` | Block management, 15 memories | 146.9 × 518.4 µm | 1,094 / 738 MHz |
| `hbf_wr_ctl_7nm_asap7.gds.gz` | Write path, control, 13 memories | 190.1 × 241.9 µm | 1,164 / 793 MHz |
| `hbf_wr_dir_7nm_asap7.gds.gz` | Pages that wait for their program | 130.9 × 70.2 µm | 1,261 / 841 MHz |
| `hbf_rd_port_7nm_asap7.gds.gz` | AXI read port | 105.8 × 86.4 µm | 1,103 / 734 MHz |
| `hbf_rd_dir_7nm_asap7.gds.gz` | Directory of a quarter of the planes | 86.4 × 86.4 µm | 1,203 / 793 MHz |
| `hbf_ecc_dec_7nm_asap7.gds.gz` | Decoder | 105.8 × 237.6 µm | 1,039 / 690 MHz |
| `hbf_sync_all_7nm_asap7.gds.gz` | Every kind of clock crossing once (test piece, not a part of the die) | 21.7 × 21.7 µm | 3,270 / 2,226 MHz |
| `hbf_base_die_drawing_7nm_asap7.gds.gz` | **Drawing** of the whole base die: pins, supplies and every block as an outline in its place. Not a finished layout | 11 × 16 mm | |

The memories are outlines: the open kit has no memory with real cells. All other blocks and their state: [docs/layout_state.md](../docs/layout_state.md). Placed databases of the blocks that wait for their routing are in the branch `layout-databases`.

## NPU and first versions

| File | Block | Process | Size |
|---|---|---|---|
| `pe_group_fp4_7nm_asap7.gds.gz` | 32 FP4 rows, built from the row macro below | ASAP7 | 389.2 × 743.0 µm |
| `pe_row_fp4_macro_7nm_asap7.gds.gz` | FP4 compute row (128 FP4) as a hard macro with clock gating, `rtl/pe_row_fp4.sv` | ASAP7 | 92.0 × 91.8 µm |
| `fp8_row_7nm_asap7.gds.gz` | FP8 row of the attention tile (64 multipliers), `rtl/attn/fp8_row_core.sv` holds its circuits today | ASAP7 | 79.3 × 79.3 µm |
| `pe_row_fp4_7nm_asap7.gds.gz` | FP4 compute row, first version | ASAP7 | 87.0 × 87.0 µm |
| `pe_row_fp4_2nm_gt2n.gds.gz` | as above | GT2N | 57.5 × 57.5 µm |
| `pe_row_7nm_asap7.gds.gz` | MAC row (64 INT8 or 128 INT4) | ASAP7 | 84.3 × 84.3 µm |
| `pe_row_3nm_gt3.gds.gz` | as above | GT3 | 54.65 × 54.65 µm |
| `pe_row_2nm_gt2n.gds.gz` | as above | GT2N | 54.65 × 54.65 µm |
| `hbf_rd_lane_7nm_asap7.gds.gz` | HBF read lane; older than the RTL, which was changed on 25 December | ASAP7 | 79.6 × 79.6 µm |
| `hbf_rd_lane_2nm_gt2n.gds.gz` | as above | GT2N | 51.8 × 51.8 µm |

- KLayout opens the files directly. The names of the 7 nm layers are not in this repository. They are in a file inside the container `openroad/orfs`: `/OpenROAD-flow-scripts/flow/platforms/asap7/KLayout/asap7.lyp`.
- All three processes are **predictive PDKs for research that cannot be manufactured**. The router reports no violation in any of them. The separate design rule check (KLayout) for 7 nm does not come out at 0,
  and has not been run on `pe_group_fp4`, `pe_row_fp4_macro` and `fp8_row`. For 3 nm and 2 nm there is no public rule file.
- **Corrected on 25 December 2026, 14:00 UTC.** The first versions of these files marked the pins but did not draw their metal (only datatype 251 of the layer). It is drawn now, in all ten files of that time. Nothing else changed.
- The group of 32 rows will be replaced: it misses 13 ps of hold time in the fast corner. Reports: `results/layout/`.
- The standard cells in the layouts belong to these PDKs and are under the BSD-3 license (`LICENSE.*`).
