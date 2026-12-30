# NPU middle core global routing

The original routed-children run stopped at GRT-0116 after 30 extra iterations and preserved 5_1_grt-failed.odb. The first global routing step took 5 hours 43 minutes 51 seconds of wall time. Of the 193,234 units of overflow in the final 3D report, 176,846 are on M7. These are routing-demand counts, independent of the 19,370 locations in the 2D marker report.

Run `python3 congestion.py RUN_DIRECTORY OUTPUT_JSON` to reproduce the marker and layer statistics from the run logs. Several reports have 10,000 markers in one orientation. Treat these as reported samples. A location can mention many nets. The r_data family occurs at 10,940 of the final reported locations. This does not assign blame to a bus or give a per-layer breakdown of those locations.

`retry.tcl` is a diagnostic replay from the original 4_cts database. It keeps M2 through M7 for signals and M4 through M7 for clocks, retains the original PDN and 25 percent routing adjustment, and disables resistance-aware routing. The comparison point is the fifth iteration. The trial permits congestion in order to export measurements. A completed Tcl process or a guide file cannot count as a pass. Any candidate must be evaluated again with the production checks including timing, overflow, placement, complete detailed routing and the project's acceptance checks.

The fresh 4_cts read found 74,178 instances, 10,897 signal pins and no prior guides. The 2,048 M7 bypass pairs are already aligned at the two boundaries. Of the 1,856 r_data pins on the upper M5 edge, 1,782 are above the footprint of a lane. Space above these four macros is 6.912 µm.

With other terminals fixed, moving all lanes down by 6.912 µm would double that space and increase total HPWL of the 2,372 attached signal nets by 3.83 percent. That shift overlaps 4,153 existing cells including 180 fixed cells. The smallest tested shift, 1.728 µm, increases HPWL by 0.25 percent and overlaps 691 cells. A physical trial of either translation would require new rows, fixed cells and placement. Retain the current geometry for the routing comparison.

## Five-iteration replay and fixed feedthroughs

The five-iteration diagnostic ended with 100,922 units of overflow, including 75,423 on M7. The earlier 30-iteration job had 193,234 in total and 176,846 on M7. The iteration counts differ. Both fifth-iteration position files reached 10,000 reported locations in each orientation. The five-iteration trial still has congestion and cannot proceed to acceptance. See retry_metrics.json for separate coordinate and 3D measurements.

The 2,048 input and output pairs on the west side of the core align in x. In the new guides, 522 of those nets span more than one global-routing grid column. The widest guide footprint spans 37.62 µm. These are guide bounds, not lengths of detailed wires.

The fixed-routing experiment uses the identical CTS database. It retains the existing supply network, macros and external pins. Of 2,048 feedthroughs, 2,018 fit on a single M7 track. The 30 remaining pin tracks have only 44–68 nm of clearance from a 288 nm rail. The LEF requires 72 nm. The signal moves 128–256 nm toward a spare track at the bottom and returns at the top. Those paths use 120 VIA67s and add 11.136 µm of horizontal metal across the block. Reloading the saved database verified all 4,096 endpoints. The isolated M6/V6/M7 GDS contains these signals, their pins, 62 horizontal and 238 vertical power straps, and 7,378 power cut arrays. The project checker found zero violations over 84 windows and 266 rules. Other logic and unconnected signal routes are outside this screen.

To reproduce the experiment, use a fresh MIDOUT directory. Set MIDODB to the original 4_cts.odb. Run bypass.tcl in OpenROAD and pass MIDOUT as the argument to select_jogs.py. Run jog.tcl and reopen.tcl in separate OpenROAD processes. Copy the verified terminals.tsv from the reference trial to MIDOUT. Run screen.py with that directory and invoke flow/drc_asap7.py on through.gds. Preserve full.odb for the comparison. The related scripts in this directory use input-only bindings for the original run. retry_fixed.tcl reads the fixed copy, keeps the same pin-access check and five global-routing iterations, and explicitly selects the other nets. Inspect overflow and verify every fixed net is still present before considering further routing.

## Fixed feedthroughs after five routing iterations

Compare the two five-iteration runs with compare_fixed.py, passing the directory of the original five-iteration run and then the directory produced by retry_fixed.tcl. The SHA-256 lists for both source checkpoints match. The terminal and macro records match byte for byte. The new guides cover 73,836 nets. The 2,048 missing names are exactly the by_i feedthroughs. Their wires were fixed in the database and verified after routing. The isolated check covers just those feedthroughs and the upper supply network.

Total excess track demand fell from 100,922 to 36,286 (64.0%). On M7 it fell from 75,423 to 12,832 (83.0%). This comparison includes a reduction in available capacity on M7 after reserving the fixed wires. M6 has 11,392 units left. M2 increased from 1,564 to 2,134. See bypass_screen/fixed_overflow.csv for all layers. The fixed 275,876.736 µm and the global router's 2,109,436 µm together give an estimated 2,385,312.736 µm. Detailed routing and timing remain open.

The nominally busiest sampled 20 µm square starts at x=480, y=120 µm. The samples contain exactly 10,000 horizontal and 10,000 vertical positions per run and may be truncated. Use the congestion totals in the router logs to assess aggregate changes. The sampled positions can help prioritise the next experiment around r_data and the gather logic.


## Data select gate placement

A separate test starts from the same full.odb with 2,048 fixed feedthroughs. Of the 1,856 AO21 drivers on the activation data bus, 1,620 directly drive the lane inputs. Of those, 1,539 also have a direct r_data terminal. The screen considered 472 such gates initially placed below the top edge of the lane macros. It used the actual legal row orientations, site grid, existing cell occupancy and every pin of all touched nets.

The [27 changes](gather/gather_moves.tsv) stayed in the original cell orientation and used vacant sites. Two independent OpenROAD sessions passed placement checks and recovered the same 2,048 feedthrough wires. For the 91 distinct affected nets, HPWL dropped from 4,045.482 to 3,778.085 µm (6.61%). The output nets shortened by 350.570 µm and the input nets by 317.291 µm. Internal branches increased by 422.784 µm and control nets decreased by 22.320 µm. A total of 31 nets became longer. These are terminal bounds, and the effect on detailed wirelength and congestion has yet to be established.

Run gather_probe.tcl and gather_nets.tcl in fresh OpenROAD sessions with the fixed database in /tmp/fixed and a writable /work. Run gather_place.py on the resulting directory and an output directory. Use gather_apply.tcl with CHECK_STAGE set to apply and then recheck in a new process. The second session reopens moved.odb, checks placement again and recomputes HPWL from the database itself. Use gather_buffers.py to generate the additional drive variants. The placement timing runs use gather_sta.tcl on separate copies, with the identical 1,000 ps SDC. The child models and constraints must match for each controlled comparison. Gather the results with gather_compare.py and the run folder. The [timing estimates](gather/timing.csv) separate reports through the 27 moved gates from the worst paths of the entire block.

## Buffer selection and independent read-back

On the same 27 moved gates, replacing four BUFx3 buffers with two BUFx12f and two BUFx6f leaves −7.7857 ps through the selected group. Strengthening place15037 as well reaches +7.2941 ps. A six-change alternative gave the same local worst setup but slightly worse whole-block total negative slack (−17,769.4 versus −17,762.4 ps). The five-change case is saved in [buffers_boost.tsv](gather/buffers_boost.tsv). The paired runs are in [timing.csv](gather/timing.csv).

The TT recheck uses the exported child Liberty models. With placement fixed, replacing just the weight_stage_ctl model reduces the reported clock-to-output arc at u_stage/sg_x[7] from 742.3834 to 643.6670 ps. Worst setup at sg[14] moves from −334.6626 to −235.9507 ps. Combining the new TT model with the five stronger buffers gives +5.4917 ps setup and +344.5541 ps hold through the 27 gates. Whole-block minimum hold is +29.9345 ps. The input r_side[12] to the register u_out.sd[15] misses setup by 50.55 ps, in addition to the separate output budget issue. The original 670 ps external delay on sg is retained.

Recreate the checkpoint with gather_checkpoint.tcl in two independent OpenROAD processes, first with CHECK_STAGE=apply and then CHECK_STAGE=recheck. Mount the moved placement in /tmp/input, this directory in /tmp/trial and the writable checkpoint directory in /work. The two pin lists must match byte for byte. Both runs passed placement and verified 74,178 instances, 27 moves, five stronger drivers, and all 2,048 fixed feedthroughs. [The saved checksum and logs](gather/selected) identify this placement. Global routing for this variant is still required. The previous overflow figures apply to the earlier feedthrough experiment.

## Recheck of the moved cells

With identical terminal and macro coordinates, the [five-iteration comparison](gather/selected/overflow.csv) routed 73,836 ordinary nets around 2,048 fixed M7 feedthroughs. Moving 27 gates and strengthening five buffers increased FastRoute overflow from 36,286 to 36,899. M4 alone increased by 507. Gains on M2 and M3 could not offset losses on M4 through M7. Keep the original placement with the fixed feedthroughs for routing.

The alternative trial sets MID_CUGR=1 for retry_fixed.tcl. It keeps M2 through M7, uses CUGR with ten global iterations, and scales the layer capacity reduction from 25% to 10%. The macro and terminal tables match the earlier fixed layout. Router and capacity settings both change, so interpret the new report separately. A trial that allows congestion still needs detailed verification.

## CUGR with the original placement

The ten extra iterations completed. The [audited report](cugr/summary.json) covers all 73,836 ordinary nets in 712,834 guide rectangles. All 2,048 pre-routed feedthroughs still had wires and stayed out of the global guide file. The macro and terminal tables match the fixed placement. OpenROAD demoted one nondefault routing rule and finished with the congestion flag set.

CUGR reports 279.78 wire overflow and 236.97 via overflow, totaling 516.75. These weighted values are separate from the 3,060 global marker locations and from detailed routing violations. The comparison with FastRoute changes both router and capacity adjustment. The raw scores cannot establish a relative improvement.

| Marker source | Count |
|---|---:|
| Vias only | 2,617 |
| Wires only | 164 |
| Wires and vias | 279 |

Within 2 µm of a child boundary, 1,963 markers are assigned to the nearest block. The four swiglu_lane instances in order account for 285, 434, 701 and 492. The remaining 51 are near weight_stage_ctl. The busiest 5 µm square starts at (575, 125) µm with 63 markers. Check pin access around the north edges of lanes 2 and 3 before changing additional cell placements. The report includes exact wire and via breakdowns per layer.

Run cugr_audit.py with the CUGR work directory, the fixed reference directory and a destination CSV. It verifies the run hashes, pin and macro coordinates, guide coverage and layer totals and records the per-marker coordinates.
