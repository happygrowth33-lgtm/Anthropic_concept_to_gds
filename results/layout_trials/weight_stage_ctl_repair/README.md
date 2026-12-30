# weight_stage_ctl · ASAP7 post-route trials

## Buffer and spacing repair

The baseline job is weight_stage_ctl_asap7_900_cg_hard. Its TT extraction had 49 endpoints over the slew limit, reaching 464.9 ps against a 320 ps limit. The independent GDS check also found two M4.S.1 edges at the same short gap. The routing database itself had zero router violations. The source RTL, clock constraints and placement outline are unchanged in the trial.

The candidate weight_stage_ctl_asap7_900_cg_hard_slew1 adds ten BUFx6f cells. It assigns 91 sinks to ten new branches, including every previously failing TT pin. The rerouted set contains ten source nets, their ten branches and net326. The OpenROAD counts at the end of six detailed routing iterations were 959, 91, 55, 7, 7 and 0. Length changed from 556,945 to 557,114 µm and the via count from 1,022,618 to 1,023,314.

A separate process reopened the saved 5_2_route.odb, checked placement, all ten driver and load partitions, the 20 buffer supply pins and the tie-net driver. All 81,793 signal nets with at least two terminals have database wires. These checks do not establish final GDS connectivity or timing. The router exports a sentinel of −1 when its Tcl wire length accessor is unavailable. The downstream metrics use the last printed total in the routing transcript, in line with flow/all.sh. Both records are retained.

Inspect the selected sinks in buffers.csv and the original timing, voltage drop and GDS findings in original.json. The time in measured/route.json is router wall time under shared compute. The 900 ps routing target and the project's standard 1,000 ps timing check are different. Review signoff, reading, both equivalence checks, independent GDS checks, power and the layout image before counting this block.

## Extracted wiring

The candidate SPEF contains 81,803 networks. The 21 rerouted ones all have connected resistor graphs. The original sink sets are preserved across every split. The 91 transferred sinks include all 49 previously failing TT endpoints.

Each of the ten original drivers sees less wiring capacitance. Their total falls from 343.02 to 225.85 fF, a 34.2% reduction. The new buffer outputs drive an additional 144.73 fF. Across all twenty resulting networks the total rises to 370.58 fF, up 8.0%. The source-side improvement comes from distributing the load between stages. Total wire capacitance increased. net326 is separate and changes from 9.963 to 10.215 fF.

SPEF wire capacitance excludes pin loading. The extracted values alone cannot establish slew, slack, dynamic power or acceptance. See measured/rc.csv for the ten individual comparisons.

## Independent spacing trial

The original net326 M4 tip at x = 22.915 µm overlaps the VDD strap's horizontal projection by 1 nm. Its vertical separation is 6 nm. M4.S.1 requires 24 nm. Two reported edges identify the same site. A 12 µm square cutout centred at (23,67) µm retains a 2 µm margin around the 8 µm core checked by the project deck. Latch-up is outside this local comparison.

| Local trial | M4.S.1 removed | All markers removed | Markers added | Total |
| --- | ---: | ---: | ---: | ---: |
| Original | 0 | 0 | 0 | 198 |
| Remove 29 nm | 2 | 6 | 4 | 196 |
| Remove 62 nm | 2 | 6 | 2 | 194 |
| Use existing M3 junction | 2 | 6 | 0 | 192 |

The last option uses x = 22.761 µm instead of 22.833 µm on M3. One VIA34 disappears. The M4 tip ends at x = 22.781 µm, giving 133 nm lateral clearance. The full DEF used in this separate trial changes only net326. Its merged GDS was checked against the original netlist. All 82,066 nets and 308 ports were covered, both supply networks form one piece each and there were no connectivity faults. This file has the original ten driver networks. The separate trial does not include the buffer repair.

The buffer trial independently chose the same M3 track at this site. The remainder of net326 differs between the two versions. Their GDS and timing results must stay separate.

## Reproduction

Use the project's ORFS environment and the exact reference run, with the RTL hash and RTLIL hash in original.json. Mount that run read-only at /tmp/input, its src at /proj and this folder at /tmp/trial. For weight.tcl use an empty /work with logs and results under asap7/weight_stage_ctl/base. Set BLOCK=weight_stage_ctl, NODE=asap7, CLK_PS=900, IO_LATENCY=260, MIN_ROUTING_LAYER=M2, MAX_ROUTING_LAYER=M5 and MACROS empty. Run OpenROAD with one thread, then reopen.tcl with ROUTE_DB pointing to the result. Use the standard eco finish sequence on the copy with the routed ODB and SDC. With this repository's Python environment, run measure.py with the original run directory and router transcript, and route.py with original run directory, trial run directory and transcript. Compare extracted SPEFs with parasitics.py in original, trial order.

For the second trial, run clip.py on the original GDS in an empty scratch directory. Run trim.py and direct.py there. Invoke trim_check.py once for each of clip.gds, end_29.gds, end_62.gds and direct.gds with the project flow on PYTHONPATH. Run compare.py on the scratch directory. To reproduce the full DEF, run direct_def.py with original and destination DEF paths, then use the same ORFS stream merge and connectivity checks as for the original.

## Post-route report with the original 900 ps constraints

The original and repaired SDC files are byte-identical. The original 49 slew pins at the 320 ps limit match the separate TT signoff list exactly. The latest ORFS finish report counts zero slew violations, zero capacitance and fanout violations, and zero hold violations. Worst setup slack changed from −76.42 to −75.91 ps. Total negative slack changed from −38,847.28 to −38,436.62 ps. The setup count increased from 1,587 to 1,591. The 900 ps timing target remains open. The project evaluates 1,000 ps separately across corners and interface budgets.

Run finish_compare.py with the baseline and candidate job directories. For the diagram, pass the corresponding two DEF files and a destination PNG to plot.py.

## Ten-buffer GDS and the original M4 violation

The post-merge stream has 1,216 BUFx6f cells. KLayout verified one instance at each of the ten planned buffer sites, accounting for the 270 nm row height on mirrored rows. The independent 266-rule window test used the same central 8×8 µm area and 2 µm halo as the original stream. Comparing exact marker geometry gives two fewer M4.S.1 and eight fewer M4.S.5 entries, no additions and 188 unchanged markers of various types. This checks the selected area only. The separate net326-only trial above has a different route.

To repeat, run primary_stream.py with the merged GDS path from an empty scratch folder, then trim_check.py slew1.gds with the project flow on PYTHONPATH. Run primary_check.py with the scratch folder path. The stream and cutout digests are in measured/primary_stream.json and measured/primary_local.json.

OpenSTA reports STA-2402 for both 900 ps runs. Activity propagation did not converge in 50 passes, so the corresponding power figures are estimates.

## Standard 1,000 ps project condition

The [timing comparison](measured/project_timing.json) records the project measurements emitted so far. Run project_timing.py on the parent and child directories to refresh this file. The TT check reports 14,297 registers in both versions. It finds zero slew violations in the candidate versus 49 in the original. Capacitance and fanout violations remain at zero. Internal setup changed from +23.6 to +24.1 ps and internal hold from +37.4 to +37.7 ps.

With 200 ps reserved for the neighbour, the controlling setup margin changed from +15.9 to +16.0 ps. The block's own output constraint still misses by 23.2 ps. Under the additional uncertainty and variation assumptions in signoff.tcl, TT register setup is −66.9 ps. No final acceptance is recorded here. Check both other corners and the independent physical and functional results before judging the layout.

## Other corners and macro views

The original and trial both use a 1,000 ps signoff clock and a 320 ps slew limit. In the SS view internal setup improves from −409.9 to −409.1 ps. At this corner the cell delays do not support the 1 GHz target. Internal hold is +60.9 ps. In FF, internal setup is +243.8 ps and internal hold is +15.9 ps.

Run slew_endpoints.py on the parent and child job directories. TT resolves 49 violations and FF resolves 35. At SS the count changes from 1,252 to 1,173. There are 86 resolved pins and seven new pins. All 85 former violations on the 211 original loads of the ten modified nets disappear. The SS limit is still exceeded on 1,166 other pins from the original run.

Pass the original and trial result directories and the saved trial DEF to slow_nets.py. Run slow_coupling.py on the two corresponding SPEFs. The seven new SS violations occur on two nets whose DEF records, drivers and loads are unchanged. Their reported slews are 320.8 to 321.5 ps. For _032059_, coupling with rerouted net2632 increases by 0.214418 fF. For _061175_, coupling with net13505 increases by 0.118099 fF. Other couplings partly offset both increases. The respective total net changes are +0.1242 and +0.0793 fF. The split between ground and coupling is measured from the individual CAP records. A controlled reroute would be necessary to isolate the causal delay contribution from each neighbor.

The final macro LEF is byte-identical to its predecessor. The pin-side check agrees on 161 bottom M5 pins and 147 right M4 pins. Use pin_sides.py from the project flow to create sides.json. Load each exported Liberty file with model.tcl and VIEW_LIB set to its path, saving each OpenROAD transcript as lib-TT.log, lib-SS.log and lib-FF.log. Then pass the original and trial jobs and the log directory to model_check.py. All three views have the same 160 signal inputs, 148 signal outputs, 26 bus groups and 491 timing groups. The Liberty inputs VDD and VSS correspond to INOUT supply pins in the LEF.

## Ten-buffer verification inputs

The [input hashes](measured/ten/lineage.json) match the original RTLIL and synthesis outputs. The same RTL sources and proof program were used. The [parent RTL proof](measured/ten/rtl_parent.json) compared 57,338 functions and detected both injected faults. The [new post-route comparison](measured/ten/lec.json) matched 34,678 functions from synthesis to the ten-buffer final netlist. The check detected both injected faults, a second driver and a stuck input that changed four functions. The [new pin-side check](measured/ten/sides.json) found all 308 pins on their designated sides. The direct routing experiment and the ten-buffer stream are separate designs.

## Ten-buffer GDS connectivity

The [full merged GDS](measured/ten/connect.json) has 82,076 nets and 646,646 pins. VDD and VSS each have one connected component. All vias touch metal, and the extraction found no connectivity faults. Four short metal remnants with no pin remain in the [same locations](measured/ten/connect_delta.json) as the parent. The longest is 34 nm. The checker counts these separately from connection errors.

## Ten-buffer full rule comparison and reading test

All 18 windows and 266 rules completed. The [marker comparison](measured/ten/drc_delta.csv) matches serialized geometry and multiplicity on the parent and candidate. All 45,939 standard-cell markers matched. Power-grid markers were zero. Wire markers changed from 10,655 to 10,677, including 10,511 exact matches, 144 removals and 166 additions. Both M4.S.1 markers disappeared. The net increase came mostly from M4.S.5, with 140 removed and 162 added. The merged GDS has 56,616 markers. All remaining wire rules belong to the project's existing exception set. OpenROAD separately reported zero detailed-route violations. A project exception does not certify clearance against a foundry rule deck.

Reproduce with ten_buffer_drc.py using the two verification folders, the ten-buffer 6_final.gds and flow/judge.py. The script checks the GDS digest, rule report and marker totals. The [precheck](measured/ten/precheck.json) runs the existing project judge against the available candidate proofs in a temporary directory. It leaves the official inventory unchanged.

The M4 engine speed test compares the simulator's interpretation of the RTL to the synthesis front end, using the same RTLIL as the parent. Splitting Verilator's generated C++ reduced compilation memory. The test workload and comparisons are unchanged. ten_read_progress.py takes the parent job folder and its reading-test build folder. It verifies the RTL module, the tested RTLIL digest and 95 mask records per channel at each reported point. The [snapshot](measured/ten/engine_progress.json) uses the latest clock count common to all four channels. The periodic counts are cumulative. A complete test and its final report are required for a pass.

### Completed M4 reading test

The [final audit](measured/ten/engine_complete.json) verifies the shared synthesis inputs for the parent and the ten-buffer trial, the test report and both raw streams. The speed case passed 1/1 with 1,945,216 shared clock samples across four channels. A separate randomized run completed 1,000,000 clocks. Neither stream recorded any mismatches. Out of 14,307 register bits in 75 named registers, 6,778 took both values in the directed test and 9,176 did so across the two runs. Five registers never changed. Toggling is a coverage indicator only.

Run ten_read_progress.py, then ten_read_complete.py, each with the parent run and the corresponding reading-test build directory. The functional comparison covers the RTL and synthesis front end. The ten-buffer final netlist has its own equivalence and physical checks.

### Project acceptance of the ten-buffer layout

The [project decision](measured/ten/decision.txt) accepts the ten-buffer GDS. The [TT rail solves](measured/ten/drop.json) used 19.74 mW at 0.70 V and a 1 ns period. Worst VDD was 3.55 mV and VSS was 3.53 mV, totaling 7.08 mV versus the 35 mV limit. The parent had the same total at report precision. The [per-terminal comparison](measured/ten/terminal_voltage.json) checks 83,703 instances on each rail. Among the ten new buffers the largest sum on one buffer was 0.856 mV.

Under the project rule of 200 ps for the neighbour, setup has 16.0 ps left at 1 GHz. The block-specific output constraints still miss by 23.2 ps. The corresponding TT value including the own pin budgets is 972 MHz. At SS, register setup misses by 409.1 ps with 1,173 transition violations. The independent deck still has 10,677 wire markers under documented exceptions. Use the [released layout](../../../gds/weight_stage_ctl_7nm_asap7.gds.gz) and [matching views](../../../gds/views/weight_stage_ctl) for parent checks.

The [typical ORFS model](measured/ten/parent_model.json) was read back independently. The model has 308 signal pins, both supplies, 26 buses and 491 timing groups.
