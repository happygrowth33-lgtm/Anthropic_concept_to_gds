# Edge A write-data paths

The reference is the fullchain guide checkpoint, including earlier guide edits on 31 signals and seven buffer outputs. The same 2,048 input bits drive the same 16 RAMs with 128 data pins each. RTL, I/O budgets, clock settings, memory models and attention ports are unchanged. The private global-routing database still needs final extraction, DRC, power-grid verification, RTL equivalence and acceptance review.

## Current trial

The [closure comparison](closure/README.md) covers the subsequent buffer and guide changes. It records the selected upper checkpoint and the discarded clock trial.

## Earlier data and control checkpoint

The last step removed ten non-inverting BUFx2 cells before the first branches of f_v[2] and f_v[3]. It kept the 16 RAM write enables, 20 first logic loads and all 2,048 data paths intact. The 34 affected control endpoints had better setup in all three corners. The other 34 control endpoints did not change. All data path measurements match the data-only checkpoint. The two edited control spans total 11.40 µm of guide centerlines, down from 596.79 µm. No additional modeled overfull edges were found. The selected copy has 64,928 cells. Separate global connection checks assigned all 129,856 power pins on a disposable copy.

| Corner | Initial whole-block common setup, ps | Final common setup, ps | Final native setup, ps | Hold, ps | Slew violations |
|---|---:|---:|---:|---:|---:|
| TT | −668.84 | −23.92 | −293.60 | +5.33 | 97 |
| FF | −298.97 | +142.64 | −137.12 | −46.54 | 67 |
| SS | −1,414.57 | −438.76 | −599.16 | +88.88 | 366 |

See the [combined stages](measured/combined.json) and [control timing](measured/controls/comparison.json). Both final checkpoints passed placement read-back. The control preflight also verified 110 links in the control trees, 16 changed control guides and four terminal boxes. The fast corner clears common setup and still fails hold. At TT the common setup shortfall is 23.92 ps on f_v[2]. Native data and write-enable inputs use 500 ps and 280 ps respectively. Detailed routing and sign-off remain open.

## Data-only checkpoint at 1 GHz

| Corner | f_d common setup failures | f_d native setup failures | f_d minimum hold, ps | Whole block common setup, ps | Block hold, ps | Slew violations |
|---|---:|---:|---:|---:|---:|---:|
| TT | 147 → 0 | 892 → 280 | +142.98 | −668.84 → −298.19 | +5.33 | 127 → 97 |
| FF | 34 → 0 | 304 → 17 | +98.18 | −298.97 → −29.34 | −46.54 | 83 → 67 |
| SS | 754 → 97 | 2,032 → 2,032 | +243.75 | −1,414.57 → −845.40 | +88.88 | 526 → 367 |

[Corner records](measured/timing.json) include all five stages. OpenSTA uses propagated clocks and global-routing parasitics. The common block check runs the project 200 ps rule. For the per-bit column, adding 300 ps to the native 500 ps input slack gives the slack under a 200 ps input delay. Hold uses each corner's minimum input constraint. Only f_d is included in the per-bit counts.

## Physical changes

* **trim** shortened 87 buffer-output guides on 60 inputs using a bounded M2–M7 search. The capacity check debits whole tracks and preserves terminal access boxes.
* **cut** removed 1,067 single-sink non-inverting hold buffers on 133 bits. **round2** separately replayed the edits from trim, expanding coverage to 749 bits with 4,302 bypassed buffers. FF hold on input 1887 fell to +4.82 ps.
* **hold** retained one additional buffer on bit 1887. Its FF hold rose to +160.28 ps. This trades back one TT and one FF slew improvement and two SS improvements relative to round2. It also leaves one extra native SS setup failure. Each unaffected bit was checked against round2.
* The data-only copy has 64,938 cells, down from 69,239. Only the edited buffer spans shrink from 148.426 to 9.004 mm of estimated guide centerlines. There are no new modeled overfull edges. Via capacity and detailed spacing remain unverified.
* The [structural comparison](measured/hold/proof.json) removed 4,301 named buffers and 4,301 intermediate wires and reconnected 749 sink inputs. No other Verilog statements changed. Each removed model was checked for Y = A at all three corners. A placement comparison checked all surviving locations, orientations, masters and supply assignments. The standard final-stage global_connect command assigned all 129,876 power pins correctly on a separate copy. The original GRT database retains the normal pre-connection state.
* OpenROAD read-back confirmed 32,019 data links, 7,066 changed guide records and 1,498 terminal access boxes. All 749 selected inputs improved at all three corners. The block's FF hold failure lies outside this data bus. The remaining worst common input path begins on f_v. Its branches drive both SRAM write enables and FIFO state.

## Replay

Use the original npu_edge_a_asap7_1000_cg_corner run, the project OpenROAD build and the ASAP7 NLDM views. Record SHA-256 manifests for all inputs. Work in a new directory with room for private databases. See the [global corner procedure](../README.md).

1. Point EDGE_DB to fullchain/short.odb and EDGE_DEST to the bus directory. Run trace.tcl and guides.tcl. Record hashes in trace.ok and dump.ok. Run ../probe.py with --guided and --input-bus once per corner on every reopened checkpoint. Each log needs GRT_VALIDATED followed by successful completion of the process monitor. The .ok files contain sha256sum entries for the log, JSON and check.tcl.
2. Run plan.py with the bus work directory, earlier edge A grid directory and trim directory. Use apply.tcl and reopen.tcl, then repeat STA. Run shortcut.py with the bus and grid directories, ASAP7 lib/NLDM and the cut directory. Run bypass.tcl and eco_reopen.tcl separately. Pass the target list in TARGETS and output file in DUMP_TSV.
3. Use refine.py for round2 and reserve.py for hold. Both use the same arguments as shortcut.py and read timing from the previous experiment. Run prepare.py with the variant folder and Liberty directory to generate apply_approved.tcl. Both trials apply the full changes to the trim database. Open each saved copy separately using eco_reopen.tcl. Run power.tcl and connect.tcl as independent checks.
4. Run verify.py after saving the SHA-256 manifests. report.py consumes the bus directory, original edge directory, NLDM directory, output directory and the trailing names round2 hold. The measured directory contains compressed logs, checks, hashes and guide tables. page.py builds the offline viewer from the Korean CSV and timing JSON. valid_tree.tcl traces each branch to its first logic or memory load. Run ../probe.py with --write-enables to collect the four control trees.

5. For the control experiment, collect valid_tree.tcl, enable_dump.tcl and pin_box.tcl on the hold database. Compare the unchanged trees with valid_report.py. Use enable_plan.py, then bypass.tcl, eco_reopen.tcl and the independent checks in enable_verify.py. Repeat the corner probe with both --input-bus and --write-enables. Run controls_report.py and combine.py. The updated viewer can also be rebuilt using page.py with --combined. The two preflight scripts should be sourced in order on a fresh copy of the selected ODB.
