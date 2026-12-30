# HBF data path, 1 ns

See the [73-net routing experiment](slew_ss/README.md) for the latest alternative. It reuses the same v4 checkpoint and logic. The original run and its detailed route are tracked separately.


The v4 job used 17 RTL files matching the working tree. Its canonical synthesis RTLIL starts with SHA-256 a32128dbeb31. The historical 19-test record belongs to aa7c70129261. A fresh directed read test on a32128dbeb31 passed all 19 tests with zero skips and zero mismatches over 801,268 sampled clocks. The comparison output contains 603 slots including 550 named registers. The separate random run compared 374,784 clocks with no differences. The route uses the original 11 SRAM locations and interfaces. A separate parent pin experiment is excluded.

The final placement check passed. Setup and hold after global repair are +63.0 and +35.5 ps with 50 remaining slew violations. The run allowed congestion to retain guides. The final two passes report 967 and 969 congested grid cells. 731 final centres are over the right memory of the first data pair, 229 over the left, five inside the 6.912 µm gap and four elsewhere. Expanding the gap alone is unlikely to address the dominant horizontal demand.

The 969 report entries carry 1,099 units of excess demand. Reading the saved OpenDB grid at the same centres gives 1,097 units. M6 accounts for 807 and M4 for 285. Two vertical markers in the centre gap have no matching excess in the saved grid. Both observations are retained in cells.csv. Counts are local to the reported cells and do not establish detailed-route DRC, connectivity or signoff.

Run python3 analyze.py to recompute the summary and CSV and python3 plot.py map.png 150 to draw the layout. The raw marker reports, placement scan, grid scan, stage log and checkpoint digests are in measured/. To refresh the scans, set HBF_ODB to the final 5_1_grt.odb and HBF_REPORT to congestion_hbf_dat_4.rpt. Run audit.tcl and grid.tcl separately with OpenROAD and capture their stdout in measured/verify.log and measured/grid.log. Both tools open the database read-only.

## Read comparison

The directed bench uses the normal HBF write suite with DAT=1. The 19 cases include continuous and individual writes, invalid fields, addresses and ordering, backpressure, erased and abandoned blocks, missing data, reset and warm reset. See measured/read_directed.csv for the actual case order and end times. The final time on the simulator clock, 801,268.02 ns, is distinct from the 801,268 comparison samples counted in differ_tests.

To audit a finished directed run, call read_directed.py with the v4 layout run directory followed by its Verilator build tree. It checks the active RTL file hashes, canonical RTLIL identifier, test names, final test totals and every comparison record. Run read_complete.py with the same arguments after the random run and read.json are complete. The directed comparison gives no assurance about detailed routing or extracted delay.


## Combined result for the current RTLIL

The two simulations compared 1,176,052 clocks. The random stage used the 120 CPU-second budget with a ceiling of one million clocks. The audit checked the full canonical RTLIL digest, the 17 input hashes against both snapshots, the test counts, both difference streams and the final read report. The first 550 slots hold register masks. The other 53 slots cover outputs and array words. With directed inputs alone, 21,502 of 30,651 register bits took both values. Combining the masks raised the count by 8,509 to 30,011 (97.91%). Every observed register changed at least one bit. Another 640 bits did not show both values. These results concern simulation of the synthesis front end. Detailed routing, physical checks, extracted timing and downstream equivalence remain separate.

## Detailed routing by completed iteration

In the first v4 pass the 100% progress message counted 40,556 markers. Recheck added 7,993 and the completed iteration reported 48,549. M2 accounts for 18,423, M4 for 10,272 and M3 for 8,861. By rule, eolKeepOut accounts for 17,865 and Short for 10,038. Layer totals and rule totals describe the same markers. The first pass took 8,563 seconds elapsed and 5,965 CPU seconds while sharing the machine with other blocks.

The second v4 pass took 5,093 seconds elapsed and 3,381 CPU seconds. The router displayed 10,050 at 100% and finalized 10,205 after rechecking, 79.0% fewer than the first pass. The recheck category includes 157 markers, while the net change from the progress display is 155. M2, M3 and M4 account for 7,773 of the final markers (76.2%). The two largest rule categories are eolKeepOut (3,942) and metal spacing (2,122). The number of shorts fell from 10,038 to 1,847. Pass 3 started with the same routing inputs.

Use ../route_rounds.py with the stagger HBM run, the hbf_dat v4 run and an output CSV path. The [iteration record](measured/drt_rounds.json) reconciles the final count of each completed pass with its rule-by-layer table. Intermediate percentages and the active pass do not enter these totals.

## Detailed routing at the SRAM edge

The saved [pass 26 report](measured/iteration25.json) uses OpenROAD iteration 25, counting from zero. There were 109 markers after 20 passes, 73 after 21, 53 after 22, and 34 after each of passes 23 through 27. The 26th pass has [34 marker records](measured/iteration25.csv) between X = 108.181 and 109.139 µm, all within 1 µm of the left edge of bank 1, column 0. All 14 shorts are on M6. Eleven short boxes touch neither original M6 net guide and three touch just one. Gaps in the CSV use the larger of X and Y box separation and the minimum over all M6 guides for the net. Guide separation alone does not establish the cause of a short.

Run route_markers.py with the v4 run directory and a separate output folder to audit the five saved reports, the iteration log and the original route.guide. The script sorts candidate signals and finds a minimum set intersecting all recorded violations by branching on the named signals at one marker at a time. The 19 candidates cover every record at this checkpoint. The detailed router can change the affected nets or geometry. Check the current report before repair. No signal was rerouted by this analysis.

## Alternate SRAM-edge guides

The separate [69-signal trial](edge_relief/README.md) cleared the 50 TT transition flags in the global RC estimate. Its worst transition is 316.5 ps with a 320 ps limit. The [original route history](edge_relief/measured/progress.json) tracks completed iterations and saved coordinates independently. The trial needs a fresh detailed route and extracted checks.
