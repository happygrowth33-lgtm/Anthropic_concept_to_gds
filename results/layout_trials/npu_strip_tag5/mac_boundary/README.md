# MAC tile with a five-bit physical tag boundary

This isolated checkpoint derives from `mac_tile_fp4_core_asap7_1000_ROWS32XA_W12` after global routing. The original eight-bit job, its scheduling and the two attention result ports are unchanged. See the [measurements](measured/summary.json). The layout archive contains the OpenDB checkpoint and its DEF, LEF, Verilog and SDC exports.

The strip has no rows for loose standard cells. This trial places three TIELO cells inside each MAC at the receivers of the unused inputs. It hides the unused output ports and retains their drivers. The upper state bits remain in place. Unique private net names keep both Verilog buses at `[4:0]` after a fresh database read. The nine deleted SDC lines belonged to the six retired ports. The 1 ns period and other delays are unchanged.

* All 56,126 existing components kept their placement and orientation. The three new cells are on legal sites and overlap no other cell. This is an incremental check against the previously checked placement.
* The fixed M2 lines measure 756, 432 and 486 nm. The exported DEF shows six VIA12s. The audit checks enclosure against the PDK's M1 pin shapes, all six new supply terminals in SPECIALNETS and their coverage by the respective M1 rails.
* The 47,858 retained guided nets have the original 458,427 rectangles. The six removed ports accounted for 34 retired rectangles. All 50,251 nets are accounted for. The Verilog check reconstructs the exact expected change and rejects an intentionally misconnected tie.
* The 5.4 × 2.43 µm OpenROAD DRC window has zero markers. A disposable in-memory bridge causes two M2 shorts.
* The new LEF agrees with the strip trial LEF including power and obstructions after exact decimal normalization. In the PDN-bearing parent DB the MX and R0 instances match all 13,390 signal rectangles and all 368 local M7 supply rectangles. The 13,382 used macro terminals each have a second endpoint and a wire. The ten tag inputs land on the expected descriptor bits. Each tile has one open output, `x_req`, and three output-only nets, `y_row[5]`, `y_row[6]` and `y_tag[4]`, consistent with the RTL slices.
* The eight- and five-bit TT placement estimates have identical max/min reports. Worst setup is −376.2675 ps from `w_valid` to `x_re[0]` and hold is +30.9973 ps. The original I/O budgets allocate 400 ps and 800 ps to that path at a 1,000 ps period.

The [RTL analysis](../verified.json) checks one-step state correspondence with identical PE groups. This physical review rechecks its input hashes. The Verilog comparison is structural. Full equivalence, detailed routing, extraction, corner timing, whole-layout DRC, power integrity, final library characterization and GDS remain open.

## TT global guide model

Re-estimating from the OpenDB guides at 1 GHz yielded setup/hold of -369.3094/+54.4720 ps on the original and -369.3094/+54.4720 ps on the five-bit model. The max and min path reports are byte-identical. Setup TNS moved from −121,898.0703 ps to −121,897.2578 ps, a change of +0.8125 ps over the entire design. The limiting path and frequency did not improve. The model substitutes nine local guides for three fixed tie routes to allow OpenROAD global estimation. The delivered physical DB retains its three fixed wires. There is no extracted timing claim.

## Reproduction

Use Python 3.11+ with assertions enabled and the same ASAP7 ORFS build as the source run. Confirm the source hashes in the JSON first.

1. Mount the eight-bit result directory as /tmp/db, an empty scratch directory as /tmp/mac and this folder as /tmp/design. Run apply.tcl with OpenROAD. Keep /tmp/mac/tag5.odb separate from the original run.
2. Start a clean process for each database. Set source_db to /tmp/db/5_1_grt.odb or /tmp/mac/tag5.odb and source export.tcl. Use work/base and work/trial respectively as /work. Run write_def in a fresh session on the saved trial and save work/def/stream.def.
3. Run window.tcl twice with /work set to work/window and work/neg. Set inject_bridge to 1 only for the negative test. Capture stdout in each run.log. With the decompressed strip PDN trial as /tmp/mac/strip.odb run strip.tcl into work/strip and hash its original compressed input into work/strip.sha.
4. Use review.project_sdc on the parent SDC to produce work/sta/mac.sdc. Set source_db and constraints to the corresponding DB and SDC. Set rc_mode to -placement. Mount the six original TT .blib files as /tmp/libs. Run timing.tcl with /work mapped to work/placement_base and work/placement_trial, capturing each run.log.
5. For GRT estimates guide_model.tcl makes a separate timing copy. OpenROAD recognizes three fixed signal paths in the physical DB as detailed wiring. The model represents only these constant paths with nine guides. Estimate with -global_routing on the original and model DBs without importing text guides. Save work/model, work/grt_model and work/grt_base logs. Use timing_model.tcl for the 458,436-guide check. Use the fixed-wire DB for physical work.
6. Hash the fixed-wire DB to work/saved.sha, compress with zstd, and hash work/tag5.odb.zst to work/tag5.ok. Run review.py with arguments work, repo, reference strip MAC LEF, ASAP7 platform directory, original SDC and output JSON. Add --grt only with both independent GRT reports present.
