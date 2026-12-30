# Routed npu_act_seg at 1 GHz

The original npu_act_seg_asap7_1000_cg layout completed detailed routing, fill, extraction, GDS merge, timing, abstract views and netlist generation. Its approval is still open. The GDS has 32 instances of ram2p_1024x72 with no internal polygons. This is the project's existing two-port research model with LEF and timing views. A memory compiler would need to supply compatible physical cells for an internally complete GDS.

The router reduced its violations through 18134, 2796, 1408, 33, 1, 1 and 0. Detailed routing and postprocessing took 3 h 43 min 44 s. OpenRCX extracted 47,499 nets. The GDS connectivity check separately covered 47,689 nets and 432,775 pins. External side placement had zero errors for 10,518 pins. RTL equivalence covers the logic around the black-box memories.

## Extracted timing

| Corner | Setup with pins (ps) | Internal setup (ps) | Hold with pins (ps) | Internal hold (ps) | Slew violations |
|---|---:|---:|---:|---:|---:|
| TT | −126.7 | +298.6 | +8.5 | +22.5 | 3133 |
| SS | −258.9 | +27.7 | +36.5 | +87.6 | 6783 |
| FF | −62.8 | +442.8 | −8.6 | +2.3 | 2227 |

The preliminary ORFS finish report gives −119.40 ps. The table uses the project timing flow with actual corner-dependent clock latency. The strict spread and uncertainty measurements are in measured/summary.json. These screens and full-chip signoff have different scope.

The final segment to dl_d_o[913] has 139 vias and 368.790 µm of physical wire, compared with 233.226 µm Manhattan separation between placed cell origins. Its SPEF contains 69.6478 fF. The plot traces the DEF geometry and marks one candidate site. Only eight of 4096 data-register segments exceed origin separation by more than 100 µm. Of 3133 TT slew errors, 2098 are buffer inputs and another 931 are data-register D inputs. Long distributed RC matters even on near-direct routes.

## Independent GDS checks

All 200 windows finished with 266 rules. The raw KLayout database and the JSON report agree on 30,183 markers, including 17,111 from cells, 13,072 from signal wires and zero from the power grid. Of the wire markers, 8,754 are M4.S.5 and 4,090 are M5.S.5. These two rules require 44 nm of parallel run on adjacent tracks. Reported edge lengths range from 1 to 43 nm. The other 228 wire markers are listed by rule in measured/gds_audit.json.

All seven wire rule IDs are on the existing project list in flow/judge.py. The 13,072 markers remain visible in measured/wire_power_markers.csv. A zero detailed-router count alone cannot establish a clean GDS. Project acceptance uses the common 200 ps neighbour allocation, which leaves +1.0 ps of TT setup, with +22.5 / +87.6 / +2.3 ps internal hold at TT / SS / FF. The original block still fails the TT transition criterion at 3,133 pins. See measured/original_assessment.json for the judge output, budgets and status at the snapshot time.

## Voltage drop of the original block

At TT, 0.70 V and 1 GHz, the power model reports 178.17 mW. The maximum VDD drop is 11.0 mV and the maximum VSS rise is 12.3 mV. Their sum is 23.3 mV against the 35 mV project budget. The hard macros contribute 0 mW in this run. These numbers cannot establish the drop with fully powered SRAMs, and replacing decoupling cells requires a fresh analysis.

## Independent experiments

1. drive.tcl swaps 1462 BUFx3 drivers for BUFx6f in a fresh in-memory copy. The TT test reuses the original SPEF. Slew errors fall to 2383 while input setup remains −126.7 ps. This ignores movement, legalization and changed route parasitics.
2. slots.py reserves distinct footprints occupied by decoupling filler cells in the original layout. It finds 2763 candidate locations for 3067 two-terminal data signals longer than 100 µm between cell origins. The search uses a 14 µm radius, a maximum added distance of 12 µm and a maximum leg of 63 percent of the direct separation. These choices are search parameters.
3. insert.tcl starts from the untouched original database, removes filler cells in memory, inserts the 2763 non-inverting repeaters, checks both new nets per repeater, verifies 5526 supply bindings and runs OpenROAD placement checking. The native command completed successfully. guide.tcl requests routes for the 5526 segments on M2 through M7 with the original 12.5 percent reservation. detail.tcl requires a full set of guides before starting detailed routing.

4. expand_slots.py holds all 2,763 placement sites of the first trial fixed. It removes the 14 µm search-radius filter and keeps the 63% maximum leg and 12 µm total added distance limits. Minimum-cost matching to unused filler footprints finds 23 more sites. The remaining 281 long nets have no legal free footprint under those limits. A further 66 TT violations are outside the two-terminal candidate set. The original placement plan and statistics were reproduced byte for byte.
5. insert_expanded.tcl verifies the second plan on the original database. The 2,786 inserted cells passed the native placement check and all 5,572 supply connections were verified. The earlier 2,763-cell experiment is routing separately. Neither plan has demonstrated a reduced extracted slew count at this stage.

The original GDS is unchanged. Rerouting, refilling, SPEF extraction, timing, voltage drop with the new decap population, physical checks and equivalence must be repeated on any selected variant.

## Full set of candidate locations

The third experiment keeps all 2,786 locations and covers the remaining 347 sink pins on 312 nets. There are 281 internal point-to-point sinks, 65 sinks on branched signals and one input-port path. Twenty-six nets each have two nearby loads that share one new buffer. Eleven of the loads are clock-gating enables. Check these paths again after extraction.

The 321 added buffers use 226 BUFx6f, 64 BUFx5 and 31 BUFx4 cells. Together with the earlier 2,786 buffers, they use 449.77842 µm² of former filler area. Merging adjacent filler spans also permits use of the remainder of a wide filler. The search exhausts the short detours first. For 166 of the new buffers the added rectilinear distance is over 12 µm, up to 54.972 µm. The electrical limit stays at 320 ps.

The independent pin audit finds each of the 3,133 original TT violations exactly once. OpenROAD checked placement and all 6,214 supply connections on a disposable copy. All 6,205 affected signals received global routes with zero overflow on M2 through M7 after two extra iterations. The router reports 593,679 µm and 65,294 vias for this subset. The estimates apply only to the rerouted signals. Success here establishes physical placement and target coverage only. In the original layout the placement model flagged 10 slew violations and just 9 overlap the 3,133 extracted violations. Use the extracted measurements to assess the electrical result.

## Reproduction

The final database and SPEF are the reference. Where the original DEF has been compacted, read 6_final.odb and run write_def in a scratch directory. Place 6_final.spef next to that DEF for analysis. Keep the source read-only. wires.py, targets.py, slots.py and geometry.py read those artifacts. plot.py reconstructs the diagram using the stored coordinates. reopen.py inspects the actual GDS hierarchy with KLayout.

For Tcl runs, mount the original results as /tmp/in, this folder as /tmp/diag, the memory timing directory as /rams, and a fresh writable directory as /tmp/out. The OpenROAD installation and ASAP7 libraries come from the same ORFS build as the original. The sizing test runs the standard signoff.tcl through its fanout report with drive.tcl sourced just after read_db. The modified STA input is included in the evidence archive. collect.py checks the original GDS hash, routing metrics, timing tables, project checks and study logs.


Reproduce the extended placement by passing the regenerated DEF directory, original signoff_TT.txt, measured/repeaters.tsv and output directory to expand_slots.py. Use the resulting expanded.tsv under measured/ for insert_expanded.tcl in the same read-only mount setup as insert.tcl. For the independent rule audit, run classify_drc.py with the .check directory and output directory, then check_signoff.py in the original project environment. The assessment calls judge.judge directly without writing the sign-off ledger.


Run remaining/survey.py and remaining/allocate.py, each with the following arguments in order.

1. Path to the regenerated 6_final.def
2. Path to the original signoff_TT.txt
3. ASAP7 RVT cell LEF, asap7sc7p5t_28_R_1x_220121a.lef
4. SRAM abstract, ram2p_1024x72.lef

The scripts read measured/expanded.tsv and save results under remaining/. The DEF replay reproduced uncovered.tsv, candidate.tsv and coverage.json byte for byte. Run remaining/check.tcl to verify the insertion. Run remaining/guide.tcl to generate guides from the original ODB, then remaining/detail.tcl in a new process with VERIFY_ONLY=1 to verify all guide endpoints and orientations. Omit VERIFY_ONLY for the detailed routing run. Run remaining/reextract.tcl only after DETAILED_CLEAN. The original project acceptance checks remain necessary. To regenerate the independent count audit, run remaining/audit.py with the path to signoff_TT.txt.

### Choosing the detailed routing run

The [partial parasitic comparison](remaining/preserved.json) reproduces all 3,133 original TT slew failures, down to the pin names and values, with the full 47,480-net SPEF. The worst transition is 829.6 ps against 320 ps. For the two ECOs, remaining/preserve.py copies the original records byte for byte except for 2,763 and 3,098 edited nets, respectively. The partial runs do not include the RC of new or changed wires.

| Added buffers | Unannotated nets | Observed TT failures | Worst failing transition |
|---:|---:|---:|---:|
| 0, original | 207 | 3,133 | 829.6 ps |
| 2,763 | 5,733 | 368 | 526.4 ps |
| 3,107 | 6,412 | 0 | — |

[Per-pin results](remaining/preserved.csv) identify which original endpoints remain slow. The smaller trial leaves 370 target pins uncovered. Its detailed route was stopped before the first full iteration finished. The saved guide and SDC can restart that iteration. [Checkpoint digests](remaining/control.json) identify the retained inputs. The 3,107-buffer trial continues with 6,205 signals to reroute. That run still needs detailed routing, full extraction and a fresh timing and physical review. The partial measurements cannot establish closure.

## First completed detailed routing pass for the 3,107-buffer trial

At the same pass the original had 18,134 violations and the buffer trial had 189,544. Shorts on M3 and M5 together rose from 890 to 84,122. The original eventually reached zero. Its routed database is preserved. The new pass provides no evidence of timing closure.

The trial input retained wires on 44,382 signal or clock nets. A separate control removes those wires while retaining placement, connectivity, 587,834 guides and 254,855 power shapes. The control has passed database read-back only. Comparing its detailed routing results under identical settings is needed to isolate the impact of existing wires. See [the pass comparison](remaining/compare_drt.py) and the retained-wire and removal scripts in the same folder.
