# Provisional clock plan for npu_spine

The parent is `npu_spine_asap7_1000_cg_probe`. The trial holds the outline, port coordinates and 1 ns period fixed. It uses an intentional 150 ps offset on each FP4 tile. The input plan and measurement reports are under `data/`.

1. Run `measure.tcl` on the parent with `CORNER` set to TT, SS and FF. The routed DB and SPEF are relative to the run mounted at `/work`. This reproduces the pin loads in `lay/npu/spine_model.py` (65 fF on tile clocks, 12 fF on other clocks and resets). The virtual clock allows extraction of absolute arrivals. Reset arrivals alone do not indicate a violation.
2. Run `depth.tcl` separately with `BLOCK` set to each child type, its run mounted at `/work`, and its TT memory and child libraries under `/rams` and `/macros`. This uses the propagated clock from `4_cts.odb` and `4_cts.sdc` with **placement-estimated** parasitics. Take the midpoint of the first rise-to-rise minimum and maximum including macro internal latency. This approximation must be revisited after child routing.
3. Run `python3 balance.py --out /tmp/spine-plan` from this directory. The optional `--partial` produces tables only, for inspecting incomplete inputs. The full calculation requires seven child types, 15 clock outputs, 13 reset outputs and both polarities in each corner. It asserts the original coordinates are unchanged.
4. For a new trial, copy the output `npu_spine_places.txt` to the isolated run's `src/flow` and rebuild CTS from the parent's placed checkpoint, then route, extract and repeat the three corner measurements.

For each branch the route residual is the existing TT pin arrival plus the old planned depth, relative to the mean of the 15 sums. Add this residual to the measured child midpoint after subtracting the intentional phase offset. The resulting `proposed_ps` is an input to the delay balancing algorithm. It can differ substantially from the physical child latency. The predicted span in `summary.json` describes the **old** routed spine paired with updated child estimates. Only the rerouted spine can show whether the new plan reduced that span.

The trial leaves `lay/npu/joints.py` and the generated production pin plan intact. Recheck child latencies, phase, reset, slew, clock pulse widths and physical checks with final child results before integration.

After routing, put all three fresh `measure.tcl` reports in `depth1/` as `TT.txt`, `SS.txt` and `FF.txt`. Run `python3 compare.py` to compare the two extracted spines using identical estimated TT child depths. The SS and FF rows only report pin metrics, since matching child corner depths are unavailable.

## Depth1 result and open timing issue

The routed depth1 signal layers have zero reported detailed-routing violations. KLayout read the GDS hierarchy (29 cells) with a 0.25 nm database unit. The 5.184 × 6594.864 µm bounding box matches the LEF. The TT span of the 15 clock branches decreased from 646.668 to 23.459 ps under the same estimated child midpoints. The SS minimum low phase improved from 316.166 to 335.933 ps. The peak SS clock slew rose from 100.328 to 117.301 ps. Use the full reports in `depth1/` to see the trade-offs. The actual clock spread with routed children remains unknown.

| Corner | Default setup (ps) | Default hold (ps) | Strict setup (ps) | Strict hold (ps) | Strict internal hold (ps) |
| --- | ---: | ---: | ---: | ---: | ---: |
| TT | 910.5 | 53.3 | 881.8 | −48.7 | 40.0 |
| SS | 857.5 | 41.6 | 827.0 | −171.2 | 62.9 |
| FF | 936.2 | 35.7 | 908.7 | 19.7 | 23.3 |

The strict check uses the project's 5% early and late derating, 25 ps setup and 10 ps hold uncertainty and 5 fF output load. Its min-delay violation is a removal check from the asynchronous reset input. Run `strict_paths.tcl` in a fresh OpenROAD process with the run's project at `/proj`, its results at `/work/results`, no `/work/views`, and the corresponding signoff environment. It repeats the timing block and reports each direction separately. The three `hold_*.txt` files show the path details.

The subsequent `rst3` experiment sources `reset_input.tcl` at the end of its local `npu_spine_clock.tcl`, introducing three non-inverting cells on the shared reset input. It starts from the same placement and depth1 clock plan. The preceding table and top-level hold reports describe depth1.

## Routed reset revision

The rst3 subdirectory holds the second revision. Three HB4 buffers now drive the shared reset input. The synchronizer, clock constraints and period are unchanged. Compare the extracted spine with the original by running `python3 compare.py --after rst3`. The TT branch span estimated with the same provisional child offsets is 25.289 ps. This is 1.830 ps above depth1 and 621.379 ps below the original. The shortest SS output low phase is 335.700 ps. The peak estimated SS clock slew is 117.301 ps at the test load.

| Corner | Default setup (ps) | Default hold (ps) | Strict setup (ps) | Strict hold (ps) | Strict recovery (ps) | Strict removal (ps) | Minimum local pulse slack (ps) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| TT | 910.5 | 53.3 | 881.8 | 40.0 | 3399.45 | 114.47 | 449.97 |
| SS | 857.5 | 77.7 | 827.0 | 57.5 | 3211.38 | 63.93 | 419.51 |
| FF | 936.2 | 35.6 | 908.7 | 23.3 | 3502.83 | 145.39 | 468.20 |

Run `async_checks.tcl` under the same environment as `strict_paths.tcl`. The recovery and removal reports cover both reset pins. Pulse width covers the two local synchronizer clocks. OpenSTA returned no separate min-period check row. The project SS output-edge diagnostic flags one 101 ps edge above 100 ps. The library slew, capacitance, and fanout violation counts are zero in all three corners. Run `python3 rst3_summary.py <run-directory>` to cross-check the saved path summaries and signoff logs.

KLayout read the finished trial GDS and the dimensions agreed with the LEF. The detailed router reported zero errors. Timing integration with routed children remains open. Synthesis is byte-identical to the original read-tested run. The synthesis lineage file records the inherited read result. There was no new read simulation for this physical change.

## Physical checks on rst3

Both formal comparisons passed, including two injected faults per comparison. The GDS checker found 798 nets, no connection faults, and one connected component on each supply. The pin checker counted 46 ports and no wrong sides. The four KLayout detail views are in `rst3/inspection/`.

The TT rail analyses used the final ODB, extracted SPEF, a 1 ns clock and the project feed model (M7, straps above every 54 tracks). The voltage maps cover 49,408 instances on each supply. The respective worst drops of 6.83 and 7.15 mV add to 13.98 mV, leaving 21.02 mV of the assumed 35 mV budget. The estimate excludes the parent and package. See `rst3/checks/map_audit.json` and `verify_drop.py`.

To reconstruct this version, use an isolated copy of the probe's sources. Install this directory's `npu_spine_places.txt` and `reset_input.tcl` under `src/flow/` and append `source /proj/flow/reset_input.tcl` to its `npu_spine_clock.tcl`. Rerun from placement, including CTS. Do not reuse the earlier clock tree.

## Standalone decision on 29 December 2026

The project judge accepted npu_spine_asap7_1000_cg_rst3. The independent GDS deck ran 266 checks across 220 windows. The 105 markers consist of 103 inside library cells and two M5.S.5 wire spacings allowed by the project. There were no supply markers. The most distant taps for NMOS and PMOS were 1.90 and 1.95 µm away. Detailed routing reported zero violations. Refer to [the exact decision](rst3/checks/judgement.txt), [marker counts](rst3/checks/drc.json) and [the exported layout](../../../gds/npu_spine_7nm_asap7.gds.gz).
