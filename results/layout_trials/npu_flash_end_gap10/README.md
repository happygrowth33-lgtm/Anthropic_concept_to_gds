# npu_flash_end | 9.984 µm lane channel

The [extracted R2 result](postroute/README.md) reached zero detailed routing violations. The [timing bounds](postroute/window.json) use the routed parent and the three corner models. All placement and global routing results below describe earlier stages.

The 1 ns trial moves all four read lanes down by 8.640 µm inside the same 649.728 × 1346.544 µm die. The host link and adapter stay fixed. The placement file has nominal coordinates. The distances below use actual macro boxes from the two OpenDB checkpoints, after snapping to the grid.

| Balanced CTS measurement | Baseline | Trial |
| --- | ---: | ---: |
| Space between lanes and link, µm | 1.344 | 9.984 |
| Worst setup slack, ps | −332.666 | −89.424 |
| Total negative setup slack, ps | −2457.410 | −440.217 |
| Worst hold slack, ps | +20.077 | +20.036 |
| Transition violations | 78 | 0 |
| Hold segments spanning over 50 µm vertically | 122 / 122 | 0 / 120 |
| Longest vertical span to a hold buffer, µm | 141.009 | 5.469 |

The gap gave the timing repair step space for buffers beside the two facing edges. The largest setup miss now runs from the link's r_valid[3] output to read lane 3. The earlier worst path ran to lane 2. Estimates use the balanced clock tree before signal routing, with the current child timing models. A placement check passed for each checkpoint. Setup remains negative. Routing, extraction and signoff are still required.

## Reproduce the measurement

Use `placement.patch` only in a separate trial copy of the project's flow, after generating the default macro positions. Keep the same synthesis, child abstracts, clock settings and constraints. Rerun floorplanning, placement and CTS. The comparison requires the two working directories on the layout machine, including the two 4_cts.odb files, ORFS logs and reports. The working databases are excluded from this small evidence package.

```sh
python3 results/layout_trials/npu_flash_end_gap10/compare.py \
    build/lay/runs/npu_flash_end_asap7_1000_cg_routed_children \
    build/lay/runs/npu_flash_end_asap7_1000_cg_gap10 \
    --openroad build/layout_work/rootfs/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
```

The script compares the source manifests, synthesized Verilog and block constraints, checks both placements in memory and matches the final setup numbers against the balanced reports. It counts two-terminal signal nets with a macro pin within 0.15 µm of a facing edge and an instance whose name starts with `hold`. A segment is one connection between two pins. Several such connections can belong to one signal. A pin's vertical displacement measures geometry only. Actual routed wire lengths can differ.

## Read-lane R2 boundary and clock placement

The three Liberty corners of the original and R2 read lanes have the same 513 data and valid inputs. At TT, the falling transition setup requirement increased by 1.09056 ps at r_valid and 13.65619 ps at r_data[87]. The same 9.984 µm gap, balanced clock tree, 1,000 ps SDC, adjacent macros and placement parasitics were used for a [controlled comparison](lane_slack.json).

| TT placement at 1 GHz | Setup, ps | Hold, ps | Setup TNS, ps |
|---|---:|---:|---:|
| Original lane timing model | −89.4235 | +20.0360 | −440.2168 |
| R2 timing model | −90.5158 | +20.0657 | −444.1293 |
| R2 with four new clock buffers | −53.2112 | +20.0657 | −381.6714 |

The [11 trials](lane_sweep.csv) include the two references, two data path changes and seven clock changes. Both data path changes made the worst setup slack more negative. For the R2 trials we kept a hold margin of at least 20 ps and required total negative slack at least as good as the R2 reference. This guard is for comparing candidates. The project checks remain unchanged. Two clock choices tied on worst setup. The x2 followed by x4 choice on lane 3 had 0.2210 ps less total setup deficit. Lane 0 uses two x4f cells. The remaining critical path is from u_link/r_valid[2] to lane 2.

The [saved trial](selected/selected.json) adds 4 buffers to the original 38,286 instances. A fresh OpenROAD process followed both two-stage clock branches to the original targets and checked the buffer power pins. The [full placement check](selected/place.log) passed. The checkpoint has no new signal routing. Its timing uses estimated RC, and setup is still negative. Global routing, detailed routing, extraction and timing checks are pending.

### Recheck the trial

Run these commands in the measurement directory with the original and R2 Liberty directories and the retained trial logs. The comparison scripts validate the working input digests before exporting reports.

~~~sh
python3 lane_inputs.py "$original_views" "$r2_views"
python3 lane_compare.py "$trial_logs/paths"
python3 lane_sweep.py "$trial_logs"
python3 lane_selected.py "$trial_logs/saved-b24/lane_clock.odb"
~~~

For the portable archive run the last verifier from its top level as follows.

~~~sh
python3 audit/lane_selected.py lane_clock.odb
~~~

To check the design again, mount the archive at /work in an OpenROAD environment and run the following command. The placement test uses the OpenDB contents without a separate timing library.

~~~sh
CHECK_PLACEMENT=1 openroad -no_init -exit -threads 1 /work/audit/lane_reopen.tcl
~~~

## Timing on the four-buffer placement by input pin

On the selected R2 trial, [2,388 timed lane inputs](selected/inputs.csv) have a setup and hold result at TT. Each lane contributes 597 endpoints. A second OpenROAD process repeated the 2,052 data and valid pins. Both results match for each launch point, endpoint and slack to five decimal places. The four r_valid inputs and lane 0 b_v_i (−0.064 ps) miss setup. No lane input misses hold. This count covers timed lane inputs and excludes other endpoints of the block.

| Lane | Worst setup, ps | Worst hold, ps | Pins below zero hold after ideal shift | Pins below 20 ps after ideal shift |
|---|---:|---:|---:|---:|
| 0 | −51.38 | +22.79 | 47 | 128 |
| 1 | −2.69 | +20.50 | 0 | 14 |
| 2 | −53.21 | +20.79 | 154 | 229 |
| 3 | −52.86 | +26.64 | 1 | 24 |

The [sensitivity calculation](selected/inputs.json) delays only the capture clock by the smallest amount that would remove each lane's worst setup deficit. It holds launch time, data path, slew and clock pessimism constant. This gives 202 negative hold slacks on these inputs, including 115 data pins on lane 2. The limiting lane 3 hold pin is r_user[8]. A count based on r_data and r_valid alone would miss it. No ideal shift has been applied to the checkpoint. Actual buffering would change several delays, including paths launched by a lane.

Run lane_windows.tcl and lane_interfaces.tcl separately against the saved lane_clock.odb mounted under /tmp/selected and the same SDC and model mounts as lane_sta.tcl. lane_windows.py verifies the two logs, their input hashes and the recorded checkpoint and exports the pin table.

## Existing data drivers on lanes 1 and 2

With the four added clock buffers in place, the [drive sweep](selected/drive/sweep.csv) evaluated nine sizes of the two existing r_valid buffers. Restoring BUFx24 reproduced all original slacks and TNS. The selected BUFx12f pair gives the best total setup slack among tied candidates with the best worst setup, at least 20 ps hold and no transition, load or fanout violations. Both instances keep their location and orientation. No clock or timing constraint was changed in this sweep.

| TT placement at 1 GHz | Four added clock buffers | Same clocks and two resized drivers |
|---|---:|---:|
| Lane 1 r_valid setup, ps | −2.69285 | +6.55565 |
| Lane 2 r_valid setup, ps | −53.21121 | −39.94116 |
| Worst setup, ps | −53.2112 | −52.8592 |
| Setup TNS, ps | −381.6714 | −365.7085 |
| Worst hold, ps | +20.0657 | +20.0657 |
| Lane inputs with a setup deficit | 5 | 4 |

The [saved database](selected/drive/result.json) reopened in two independent OpenROAD processes. The first checked placement of all 38,290 instances, the four added clock buffers, both data paths, driver positions and power connections. The second reproduced the [pin comparison](selected/drive/pins.csv) on all 2,388 timed inputs. Only the two intended r_valid pins changed. The largest deficit now ends at lane 3 r_valid, followed by lane 0. This trial has no routed or extracted result.

To reproduce, mount the four-buffer checkpoint as /tmp/selected/lane_clock.odb and use lane_resize.tcl with the same model mounts. For the selected run set SAVE_ONE and SAVE_TWO to 12f and mount a writable /work. Mount the new resized.odb as /work/lane_clock.odb for lane_resize_reopen.tcl with CHECK_PLACEMENT set. Use it under /tmp/selected for lane_interfaces.tcl. lane_resize.py checks the sweep, saved database and independent measurements, with subdirectories resize, saved12f and recheck12f.

### All violating endpoints at the parent

The [whole-parent report](selected/drive/parent_paths.csv) uses one worst path per endpoint, the 12f placement, the released R2 TT Liberty view and the same 1 ns constraints. The 13 negative setup paths account for −365.7085 ps total slack. The four that end on read lanes are exactly the four from the 2,388-input report.

| Direction | Endpoints below zero | Worst ps | Total ps |
|---|---:|---:|---:|
| Link to read lane | 4 | −52.86 | −144.24 |
| Read lane to link | 2 | −51.96 | −74.07 |
| External input to link | 3 | −48.25 | −96.76 |
| External input to adapter | 4 | −14.30 | −50.63 |

With data delays and clock transitions fixed, shifting the relative lane clock by d adds d to one setup slack and subtracts d from the other. The two opposite slacks on lane 3 sum to −104.82 ps. Their minimum can reach at most −52.41 ps by clock shifts alone. Lane 0 has an analogous bound of −36.74 ps. These bounds depend on the estimated delays. Rerun lane_parent_paths.tcl on the saved drive trial, then lane_parent_timing.py with the resulting log directory. The script verifies the entire TNS, checks the model against gds/views/npu_rd_lane and compares the failing inputs with the per-lane table.

### Bidirectional buffer trials

Each trial in the [paired comparison](selected/drive/reciprocal.csv) adds one repeater to each r_valid and wr_a path on lanes 0 and 3. The sweep uses BUFx12f, BUFx6f and BUFx3 and three target positions, at 18%, 50% and 82% of the source-to-sink distance. The script selects nearby legal sites in the gap and checks placement, signal continuity and power-pin connectivity before measuring. All nine placements passed the placement check. The best of the nine had −68.76 ps setup and +20.07 ps hold. The reference has −52.86 ps setup and +20.07 ps hold. Retain the saved two-driver trial. No extra repeaters from this sweep are in the selected design.

Use lane_reciprocal.tcl on the saved 12f database, then lane_reciprocal.py with the output directory. The [results](selected/drive/reciprocal.json) contain the legal sites and hashes. The placement estimate cannot determine whether a different routing pattern would help.

### Inputs to global routing

The [isolated run](selected/drive/global_inputs.json) uses the saved two-driver placement and the original gap10 SDC, with the accepted R2 read-lane abstracts, link host and adapter. The routing flow loads an ORFS typical model per macro. Per-corner STA uses the dedicated TT, SS and FF views. The database and all input hashes are recorded separately from the timing measurements.

### R2 global routing and the local channel check

The [like-stage comparison](selected/drive/global/layers.csv) uses the initial FastRoute result in each run. The older 1.344 µm parent had 53,203 units of routing overflow. Two executions with the 9.984 µm parent and the accepted R2 lane showed zero at the same stage. The original and updated parents have different net counts, placements and child model inputs. The result cannot isolate any one change.

The first updated execution stopped during repair under a resource limit. The second saved the initial state and completed the entire global routing step. [Checkpoint data](selected/drive/global/comparison.json) includes both sets of hashes. The initial guide covers 27,161 nets. The routing flow added 61 design buffers and 1,977 hold buffers. The guide after incremental repair covers 29,199 nets.

| ORFS timing estimate at 1 ns | Before repair | After repair |
|---|---:|---:|
| Setup slack, ps | −172.82 | −172.82 |
| Hold slack, ps | −65.47 | +19.78 |

The [post-repair report](selected/drive/global/5_global_route.rpt.gz) has 29 setup violations, zero hold violations and zero transition violations. The worst input is r_pl_data[1] at u_adapter. Its external delay is 650 ps and its local data net contributes 0.27 ps. The reported data arrival and required times are 2,064.27 and 1,891.45 ps. Shortening this one local wire cannot recover the deficit. Review clock arrival and the interface budget together. The experiment leaves the constraint untouched.

To repeat the comparison, pass global_checkpoint.py the older routed-children run directory, the first trial directory and the replay directory in that order. The post-repair data requires the verified completion manifest. The first-route overflow figures do not measure detailed routing violations.

See the [separate channel study](bridge/README.md) for the 3,007 fixed signal routes. The local geometry is independent of the complete-block router and its timing estimate.
