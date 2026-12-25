# GDS files

| File | Block | Process | Size |
|---|---|---|---|
| `pe_group_fp4_7nm_asap7.gds.gz` | 32 FP4 rows, built from the row macro below; belongs to `wip/fp4_tile` | ASAP7 | 389.2 × 743.0 µm |
| `pe_row_fp4_macro_7nm_asap7.gds.gz` | FP4 compute row (128 FP4) as a hard macro with clock gating; belongs to `wip/fp4_tile` | ASAP7 | 92.0 × 91.8 µm |
| `fp8_row_7nm_asap7.gds.gz` | FP8 row of the attention tile (64 multipliers), `rtl/attn/fp8_row.sv` | ASAP7 | 79.3 × 79.3 µm |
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
- **Corrected on 25 December 2026, 14:00 UTC.** The first versions of these files marked the pins but did not draw their metal (only datatype 251 of the layer). It is drawn now, in all ten files. Nothing else changed.
- The group of 32 rows will be replaced: it misses 13 ps of hold time in the fast corner. Reports: `results/layout/`.
- The blocks of the HBF base die are not here yet. The table in [docs/npu_hbf_design.md](../docs/npu_hbf_design.md), section 9, shows which are finished; their files follow with the final versions.
- The standard cells in the layouts belong to these PDKs and are under the BSD-3 license (`LICENSE.*`).
