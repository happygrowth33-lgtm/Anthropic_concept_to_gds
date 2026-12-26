# GDS files

| File | Block | Process | Size |
|---|---|---|---|
| `pe_group_fp4_7nm_asap7.gds.gz` | 32 FP4 rows (`wip/fp4_tile`), built from `pe_row_fp4_macro`; FF/TT/SS signoff added | ASAP7 | 389.2 × 743.0 µm |
| `pe_row_fp4_macro_7nm_asap7.gds.gz` | FP4 compute row (128 FP4) hard macro, `GATE=1`, rebuilt under `±5%` OCV + `40/20 ps` unc | ASAP7 | 92.0 × 91.8 µm |
| `fp8_row_7nm_asap7.gds.gz` | FP8 attention row (64 MACs, `rtl/attn/fp8_row.sv`), `GATE=1`, OCV signoff + KLayout DRC | ASAP7 | 79.3 × 79.3 µm |
| `pe_row_fp4_7nm_asap7.gds.gz` | FP4 compute row, first version | ASAP7 | 87.0 × 87.0 µm |
| `pe_row_fp4_2nm_gt2n.gds.gz` | as above | GT2N | 57.5 × 57.5 µm |
| `pe_row_7nm_asap7.gds.gz` | MAC row (64 INT8 or 128 INT4) | ASAP7 | 84.3 × 84.3 µm |
| `pe_row_3nm_gt3.gds.gz` | as above | GT3 | 54.65 × 54.65 µm |
| `pe_row_2nm_gt2n.gds.gz` | as above | GT2N | 54.65 × 54.65 µm |
| `bch_enc_7nm_asap7.gds.gz` | HBF BCH(576,512) encoder (`rtl/hbf_ecc/bch_enc.sv`), clock-gated (`GATE=1`), KLayout DRC | ASAP7 | 53.9 × 53.9 µm |
| `hbf_rd_dir_7nm_asap7.gds.gz` | HBF base-die read directory (`rtl/hbf/hbf_rd_dir.sv`, `PL_LG=7`, `GATE=1`), OCV signoff | ASAP7 | 77.3 × 77.3 µm |
| `hbf_rd_xbar_7nm_asap7.gds.gz` | HBF base-die 4-port × 128-plane crossbar (`rtl/hbf/hbf_rd_xbar.sv`, `PL_LG=7`, `GATE=1`, 6,675 pins), OCV signoff | ASAP7 | 216.0 × 129.6 µm |
| `hbf_rd_port_7nm_asap7.gds.gz` | HBF base-die read port (`rtl/hbf/hbf_rd_port.sv`, `PL_LG=7`, `GATE=1`), OCV signoff | ASAP7 | 92.2 × 92.2 µm |
| `hbf_rd_sense_7nm_asap7.gds.gz` | HBF base-die sense tracker (`rtl/hbf/hbf_rd_sense.sv`, `PL_LG=7`, `GATE=1`), 6/6 OCV PASS + KLayout DRC | ASAP7 | 17.5 × 17.5 µm |
| `hbf_rd_fill_7nm_asap7.gds.gz` | HBF base-die page-buffer fill + descrambler (`rtl/hbf/hbf_rd_fill.sv`, `PL_LG=7`, `GATE=1`, 5,579 pins), OCV signoff | ASAP7 | 162.0 × 129.6 µm |
| `expert_lists_7nm_asap7.gds.gz` | Vector unit: MoE expert-list builder (`rtl/vec/expert_lists.sv`, `GATE=1`), 6/6 OCV PASS + KLayout DRC | ASAP7 | 22.0 × 22.0 µm |
| `router_top4_7nm_asap7.gds.gz` | Vector unit: MoE top-4 router (`rtl/vec/router_top4.sv`, `GATE=1`), OCV signoff | ASAP7 | 97.5 × 97.5 µm |
| `hbf_rd_lane_7nm_asap7.gds.gz` | HBF read lane (`rtl/hbf_rd_lane.sv`), re-timed + `GATE=1`, OCV signoff | ASAP7 | 73.4 × 73.4 µm |
| `hbf_rd_lane_2nm_gt2n.gds.gz` | HBF read lane; older than the RTL, which was changed on 25 December | GT2N | 51.8 × 51.8 µm |

- KLayout opens the files directly. The names of the 7 nm layers are in `flow/platforms/asap7/KLayout/asap7.lyp` of OpenROAD-flow-scripts.
- All three processes are **predictive PDKs for research that cannot be manufactured**. The router reports 0 DRC violations in all 18 files. KLayout ASAP7 DRC (`257` deck rules) has been run on 5 blocks — `pe_row` (`17,861` markers, latchup `12.41 µm`), `bch_enc` (`9,375` markers, latchup `12.41 µm`), `fp8_row` (`18,614` markers, latchup `12.41 µm`), `expert_lists` (`1,921` markers, latchup `8.84 µm`), and `hbf_rd_sense` (`1,307` markers, latchup `6.63 µm`) — all passing the `< 30 µm` latchup well-tap limit with 0 gate-spacing markers on the newly checked blocks; KLayout DRC has not yet been run on the remaining ASAP7 layouts. For 3 nm and 2 nm there is no public rule file.
- `pe_group_fp4` now has full FF/TT/SS OpenSTA signoff in `results/layout/pe_group_fp4_signoff_{FF,TT,SS}.txt` (with `±5%` OCV + `40/20 ps` uncertainty) and `pe_group_fp4_signoff_base_{FF,TT,SS}.txt` (`40 ps` setup uncertainty, no OCV/hold uncertainty). Note that macro `.lib` abstracts omit power tables, so `pe_group_fp4` power/IR reports reflect top-level glue/clock only (~`1.10 mW`; 32 × `25.37 mW` ≈ `812 mW` busy). Reports and metal renders: `results/layout/`.
- The standard cells in the layouts belong to these PDKs and are under the BSD-3 license (`LICENSE.*`).
