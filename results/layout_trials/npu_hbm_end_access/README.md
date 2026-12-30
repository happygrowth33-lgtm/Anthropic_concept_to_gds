# HBM end of a channel strip, 1 ns

A detailed routing snapshot of the stagger placement has 3,226 violations at the sixth completed pass (OpenROAD file index 5). 1,926 lie in the last 4 µm of the east boundary. Pass nine completed with 3,034. The spatial counts are for pass six only.

Both archived CTS databases have the same RTL sources, the same die, the same routing parameters and 24 SRAMs. Both pass check_placement. All 10,058 external terminals have identical names, layers and pin rectangles. The inset placement expands the open region to the east of the rightmost SRAM from 2.592 to 14.256 µm. This is geometric clearance, with standard cells and power wiring still present. The estimated signal HPWL increases by 2.12% overall and 5.03% for nets with a right-edge port. HPWL uses pin centres and is summed over each design's signal nets after CTS. Different buffering affects net counts. Neither estimate is a routed length.

For the comparison, the original global routing settings include CUGR with adjustment scale 0.4, a 1 ns period and one worker. The inset test starts from its own restored CTS checkpoint in an isolated folder. Keep the stagger run active until both the actual route quality and timing can be compared. The inset option has no detailed-route or signoff result in this snapshot.

Run python3 compare.py to regenerate measured/comparison.json, then python3 plot.py map.png 150 to plot. To refresh each placement scan, set INPUT_ODB to the corresponding 4_cts.odb, run measure.tcl in OpenROAD and gzip its stdout into measured/stagger.tsv.gz or measured/inset.tsv.gz. The terminal comparison uses sorted full IO records. The report index is zero-based, while the JSON keys under stagger_marker_snapshots count completed passes starting at one.

## Post-repair results

The inset run completed global routing and stopped at the requested checkpoint after 3,269 seconds of wall time. Its original CTS files still match the saved hashes. The two global route reports show zero setup, hold, slew and capacitance violations. Their worst setup slacks are +140.64 ps for stagger and +150.67 ps for inset. These are global estimates.

| After timing repair | Stagger | Inset |
|---|---:|---:|
| CUGR wire and via overflow | 1,269.29 | 1,442.98 |
| Maximum overflow on an edge | 10.54 | 7.48 |
| Reported congestion positions | 3,698 | 4,245 |
| Positions in the easternmost 4 µm | 472 | 6 |
| M4 positions at x = 140–180 µm | 363 | 942 |

Vertical overflow falls by 50.88% while horizontal overflow grows by 26.10%. Total overflow rises by 13.68%. Retain the stagger detailed run. Its tenth completed pass recorded 2,861 violations. A future inset trial should address the central M4 concentration. The inset placement has no detailed-route pass to compare yet. Coordinate reports round fractional demand and do not reproduce the CUGR total by summing their entries.

Refresh the post-repair congestion reports under measured/ and run global_summary.py with the stagger and inset run directories. Run global_plot.py with an output PNG path and a DPI value to compare the two maps at the same scale.

## Detailed routing around the write port

Pass 11 has 2,718 markers. The rightmost 4 µm accounts for 1,834, down from 1,926 at pass 6. The rest of the block fell from 1,300 to 884. Only 92 of the 508 fewer markers came from this edge. Of the 1,834, 505 are on M6 and 484 on M5.

Within the 4 µm band, 1,235 markers name at least one pw_data net. Bits 384–511 appear in 772 markers. Bits 0–383 appear in 588. The two groups share 125 of these markers. Each high bit connects an SRAM output directly to its external port and to three D inputs in the write assembly registers. Each lower bit has one inverter output on its port net. This matches the RTL assignment of the 128 active bits and three stored 128-bit parts. The signal names, direction, layer, inner X and centre Y of all 1,340 east pins match across both global routing databases.

| Nets | Baseline HPWL, µm | Inset HPWL, µm | Baseline guide area, µm² | Inset guide area, µm² |
| --- | ---: | ---: | ---: | ---: |
| pw_data[384–511] | 21,258.7 | 21,273.5 | 2,231.1 | 2,081.1 |
| pw_data[0–383] | 2,013.6 | 1,302.7 | 1,581.0 | 1,272.1 |

HPWL uses the port's inner X coordinate, centre Y and the average pin positions of every attached instance. Guide area uses the per-net, per-layer union of global route guide rectangles inside the last 4 µm. The sums include overlapping guides of different nets or layers. These are two estimates measured after global routing. Neither measures actual wire length or predicts a detailed violation count for the inset placement.

Run east_loads.tcl on each 5_1_grt.odb, specifying INPUT_ODB and OUTPUT_TABLE. Gzip the tables as measured/stagger-east.tsv.gz and measured/inset-east.tsv.gz. Run east.py with the two route.guide files in that order. The two compressed guide subsets under measured also work as inputs once decompressed. See east.csv for all 512 signals.

## Two-bank east clearance trial

The [isolated patch](east_pair.patch) moves u_hw columns 14 and 15 from x = 223.776 and 235.440 µm to 223.344 and 231.120 µm. Both keep y = 34.560 µm and their orientation. The other 22 SRAMs keep their locations. The die measures 243.648 × 64.800 µm. The outer channel increases from 2.592 to 6.912 µm and the gap between those two banks decreases from 6.048 to 2.160 µm. M5 VSS and VDD centres in that gap are at 229.740 and 229.836 µm. Both supply grids passed the floorplan connectivity check. The same 10,058 external terminals have the same 10,146 rectangles at the floorplan and CTS checkpoints.

The input manifest records 448 identical files. From the same placement database, the first clock repair stopped at RSZ-0060 after 11,821 hold buffers and +15.004 ps hold. The [trial hook](east_pair_pre_cts.tcl) raises the buffer limit from 80 to 95 percent. The 1 ns period and 60/30 ps setup/hold repair targets are unchanged. The retry inserted 12,047 hold buffers, compared with 11,891 on stagger. Hold slack was +30.005 ps at the repair step and +29.918 ps after legalization, 0.082 ps below the repair target. Final placement, setup, hold, transition, load and fanout checks passed at TT. The [review](measured/pair/review.json) records both database hashes. The total signal HPWL changed from 466,073.132 to 466,071.845 µm. For 1,322 signals touching the east boundary, HPWL fell from 85,026.854 to 84,484.839 µm. Different numbers of buffers limit direct comparisons.

### Timing sensitivity before global routing

The generated CTS constraints differ only in the virtual external clock latency, 226.8 ps on stagger and 237.7 ps on the trial. The nominal TT results at those respective latencies are +144.10/+29.58 and +152.07/+29.92 ps for worst setup/hold. The [paired runs](measured/pair/latency/sensitivity.csv) apply each latency to both databases. They retain the original input arrival times in the CTS SDC at every corner.

| Corner at 226.8 ps | Stagger setup, ps | Two-bank setup, ps | Stagger hold, ps | Two-bank hold, ps |
|---|---:|---:|---:|---:|
| TT | +144.10 | +162.46 | +29.58 | +19.02 |
| FF | +187.15 | +197.98 | +21.45 | +20.24 |
| SS | −25.57 | −7.14 | −20.05 | −35.74 |

At the later fixed latency, two-bank SS hold is −24.84 ps. The SS setup path starts at the request queue SRAM. The SS minimum-delay path starts at a dm input, so the assumed relative arrival and clock latency matter. These are sensitivity tests using placement RC and SRAM timing proxies. The project instead recomputes the clock midpoint and adjusts joint minimum input delay at each corner. Extracted routing is still required.

To repeat, use east_pair.py with the stagger job and a new folder. Run the existing floorplan, placement and CTS steps, adding the trial PRE_CTS_TCL for the retry only. Run east_pair_check.tcl and measure.tcl on their respective saved databases, then use east_pair_review.py on the trial folder. For fixed latencies, run east_pair_sta.tcl with the saved database and SDC mounted under /tmp/input, the project's four SRAM families under /rams, CORNER set per run and IO_LATENCIES containing both values. east_pair_timing.py checks the two log hashes and the worst paths, slacks and TNS. The clock_by_corner experiment uses east_pair_corner.py to emit a separate pre-route script from the timing portion of flow/signoff.tcl. The accepted project flow is unchanged.

### Corner-specific timing with the project joint constraints

[Six separate analyses](measured/pair/clock_by_corner/timing.csv) compute the I/O clock midpoint from the clock tree in each database and corner. At the interfaces, the minimum input delay is −40 ps at TT, −30 ps at FF and −58 ps at SS. Timing uses the project libraries, the R2-independent HBM RAM views and estimated placement RC. These checks use the project's timing code through the clock frequency report. Only the database and RC source change for the pre-route experiment. All values below are in ps.

| Corner | Stagger clock | Pair clock | Stagger setup | Pair setup | Stagger hold | Pair hold |
|---|---:|---:|---:|---:|---:|---:|
| TT | 222.1 | 228.9 | +142.67 | +160.87 | +24.88 | +21.12 |
| FF | 179.1 | 184.1 | +180.32 | +199.92 | +13.49 | +10.34 |
| SS | 294.7 | 304.7 | −25.57 | −7.14 | +29.85 | +24.16 |

The two-bank placement improved SS internal setup by 18.43 ps. SS input setup changed from −5.9 to +11.6 ps. All six hold minima are positive in this experiment. The lowest pair hold is at FF. The SS setup path still misses the 1 GHz target. Do not use the constant I/O scenario as a corner pass criterion.

The original joint wildcard hw_d* also selects the hw_data output bus. STA-0440 warns that input delay on an output is ignored. The saved constraints on both layouts retain all 2,048 hw_data output delays and 2,048 hd_data input delays at 200 ps. The audit also verifies the 2,048 actual hw_d and hd_d joint constraints in each saved SDC. Original cell library warnings are retained in the logs.

### Global routing after timing repair

All three trials use the same 1 ns target and CUGR settings. The [two-bank result](measured/pair/review.json) preserves 10,058 external terminals, their 10,146 shapes and 22 of 24 SRAM positions. Both M5 supplies remain connected after routing. The numbers below use the final post-repair congestion report for each global route.

| Placement | CUGR overflow | Markers | Last 4 µm | M4 at x = 140–180 µm | Setup |
|---|---:|---:|---:|---:|---:|
| Stagger | 1,269.29 | 3,698 | 472 | 363 | +140.64 ps |
| Thirteen banks moved | 1,442.98 | 4,245 | 6 | 942 | +150.67 ps |
| Banks 14 and 15 moved | 478.53 | 2,652 | 18 | 331 | +131.64 ps |

Moving only two banks reduces overflow by 62.3% and east markers by 96.2%. The global routing setup margin falls by 9.00 ps. Detailed routing must establish the via and wire violations with this geometry. The original stagger route is still the control.

### Three corners on both global routes

Use east_pair_corner.py with --global on both emit and collect to apply the project clock midpoint and I/O transition settings to the loaded global routes. The [six measurements](measured/pair/grt_by_corner/timing.csv) use estimated global-route RC. TT setup/hold moves from +139.04/+28.47 to +138.50/+22.93 ps, FF from +180.70/+21.83 to +179.74/+17.93 ps, and SS from −24.85/+31.66 to −36.90/+25.35 ps. At SS the worst path changes from a read queue SRAM output to dm[318] through hold13432 and the reduction logic into u_hr.ff.u_q.n[4]. The 500 ps input budget is unchanged. Detailed routing and extraction are still required.

### Detailed routing of the two-bank placement

At the eighth completed pass the two-bank placement has 644 violations against 3,097 for the stagger placement at the same pass. The seventh pass had 705 and 3,135 respectively. Routing continues on both copies. Counts use the router's completed checks.

The sixth pass is the latest with saved marker coordinates for both placements. The [region comparison](measured/pair/detail/central_m4.json) checks each report against its SHA-256 and reconciles three disjoint regions with the total. Marker centers define membership.

| Region | Stagger | Two-bank | Change |
|---|---:|---:|---:|
| Eastern 4 µm on all layers | 1,926 | 0 | −1,926 |
| M4 between x = 140 and 180 µm | 140 | 206 | +66 |
| All other locations and layers | 1,160 | 613 | −547 |
| Total | 3,226 | 819 | −2,407 |

Within the M4 band, 147 of 206 markers lie between the SRAM rows at y = 30.240–34.560 µm. Another 48 are at or above y = 62.208 µm. The densest 2 µm square starts at (172, 32) µm and contains 36 markers. End-of-line keepouts account for 105 markers across the entire band. Check the same locations in the next saved two-bank report before changing the placement again.

Run east_detail.py on the two active run directories, then central_m4.py with a CSV destination. The spatial comparison uses only matching passes with both saved DRC reports.

## Results through pass 15

| Completed pass | Original staggered placement | Two banks moved | Fewer violations |
|---|---:|---:|---:|
| 12 | 2,648 | 212 | 92.0% |
| 13 | 2,619 | 199 | 92.4% |
| 14 | 2,561 | 133 | 94.8% |
| 15 | 2,415 | 122 | 94.9% |

At pass 15 the two-bank placement also used 1,421 µm less wire and 1,835 fewer vias. The router reported 896 fewer shorts. [The comparison](measured/pair/detail/comparison.json) uses the total after each completed pass. The intermediate counter printed at 100% can change during the subsequent checks. Both candidate placements continued into the next routing pass.

## Pass 16 and the SRAM channel

At the next saved snapshot the two-bank placement had **105 violations against 2,353** at the same pass, a 95.5% reduction. Its rightmost 4 µm had zero violations against 1,712. The central M4 count increased from 4 to 28. Twenty-seven of the 28 lie in the 4.320 µm gap between SRAM rows.

[The local map](measured/pair/detail/channel_map.json) counts marker centres in the half-open box x = 174–176 µm and y = 30–32 µm, selected by the pass 16 M4 concentration. This box lies next to the upper-left corner of u_pd column 1 at (175.824, 30.240) µm. All 66 centres of the new placement inside the box lie above the bottom row of SRAMs. Each marker is counted once. The numbers below include cut layers.

| Completed pass | Original, all layers | Two moved, all layers | Original M4 | Two moved M4 |
|---|---:|---:|---:|---:|
| 6 | 76 | 55 | 24 | 19 |
| 11 | 71 | 56 | 26 | 18 |
| 16 | 10 | 66 | 0 | 23 |

The 66 markers account for 62.9% of the remaining total. They involve 30 nets in 20 pairs and include 36 end-of-line keepouts and 20 shorts. The pairs net756 with pd_data[49] and p_d[248] with pw_data[444] have nine markers each. Recheck the same coordinates in the next archived pass before changing the placement. Run channel_map.py with an output directory after east_detail.py to regenerate the Korean table and interactive plot.


## Pass 17 totals

The two-bank placement reached 65 violations, down from 105 in pass 16. The original placement at the same pass had 2,337. The two-bank run used 1,398 µm less wire and 1,719 fewer vias. The latest matched coordinate report remains pass 16. The 66 local markers from that earlier report cannot be carried over to pass 17.

## Two-bank routing through pass 21

The two-bank route and the original route use the same detailed-route command. These are counts from the recheck at the end of each pass.

| Completed pass | Original | Two banks moved | Shorts in the new placement |
|---|---:|---:|---:|
| 18 | 5,664 | 110 | 40 |
| 19 | 3,127 | 27 | 11 |
| 20 | 2,782 | 25 | 12 |
| 21 | 2,608 | 25 | 9 |
| 22 | Pending at this snapshot | 6 | 4 |
| 23 | Pending at this snapshot | 6 | 4 |
| 24 | Pending at this snapshot | 6 | 4 |
| 25 | Pending at this snapshot | 6 | 4 |
| 26 | Pending at this snapshot | 6 | 4 |

At pass 20 the new placement uses 2,177 µm less wire and 6,906 fewer vias. The router changed from optimization to guide tile passes after pass 19. [The parser](../route_rounds.py) now recognizes each DRT-0195 phase and rejects folded results. Counts from the same pass and reports with actual marker positions are kept separately.

[The pass 21 coordinate report](measured/pair/detail/5_route_drc.rpt-20.rpt.gz) shows nine markers in the fixed 2 µm square, down from 66 on pass 16. They comprise five shorts, three end-of-line keepouts and one end-of-line spacing violation. Only five of the nine shorts on the full block lie in this square. One of the four outside it is between net224 and VDD on M4. The [map](measured/pair/detail/channel_map.json) records available passes independently for each layout. Missing coordinate reports are shown as pending. No pass in this table meets the zero-violation routing requirement.

[The complete routing log excerpt](measured/pair/detail/drt_rounds.log) reports six violations on each of passes 22 and 23. Both passes show three M2 shorts, one M3 short and one spacing violation each on M2 and M4. The number of vias changed from 291,274 to 291,278. Identical totals by layer do not establish that the same nets are involved. The last coordinate report at that point is from pass 21.

[Pass 26](measured/pair/detail/5_route_drc.rpt-25.rpt.gz) places all four remaining shorts in the fixed square. The three M2 conflicts are pd_data[41] with net746, p_d[216] with p_d[374], and p_d[382] with p_d[499]. On M3, p_d[499] also conflicts with p_d[254]. The M2 spacing marker touches u_pd.m.col[0].u_ram and pw_data[496]. The M4 marker is between VSS and clknet_1_1_0_clk_regs. Both spacing markers are outside the square.

The [pass 31 report](measured/pair/detail/5_route_drc.rpt-30.rpt.gz) contains three spacing markers and no shorts. In the fixed square, one M4 marker remains between the second SRAM column and p_d[252]. Outside it the M2 pw_data[496] marker moved 0.540 µm in Y since pass 26. The M4 VSS to clknet_1_1_0_clk_regs marker kept the exact same rectangle. The router counted one M4 spacing marker in each of passes 33 through 35. The full-layout table in [the map generator](channel_map.py) uses the most recent coordinate report. Its pass number may lag the router counts.

### Persistent M4 spacing

[Six saved marker files](measured/pair/detail/clock_gap.json) for passes 26, 31, 36, 41, 46 and 51 contain the same rectangle. Only this marker remained at passes 36, 41, 46 and 51. [The two-bank DEF](measured/pair/detail/clock_rule.def.txt) binds clknet_1_1_0_clk_regs to CTS_NDR_0. The M4 width is 24 nm and the required spacing is 48 nm. The VSS shape ends at y = 32.412 µm, exactly where the marker starts. Its top is at y = 32.448 µm. The 36 nm interval is 12 nm short.

[The grid audit](pair_check_gap.tcl) reopened the two-bank global database. All 24 memories and every shape on 10,058 external terminals match the recorded grid, and both supply networks are connected. [The marker check](gap_review.py) verifies the six reports and the clock binding. A shift by one M4 pitch would give 84 nm to this rail if the detailed segment were straight. The detailed result below records the actual detour.

TritonRoute skipped zero-based indices 36, 47 and 48. The [parser](../route_rounds.py) preserves the explicit gap in the excerpt and pairs results by OpenROAD index. No results are inferred for passes 37, 48 or 49.

### Completed two-bank trial

The [router log and counts](measured/pair/detail/final_route.json) agree on zero detailed route violations, zero antenna nets and zero antenna pins after 51 measured iterations. OpenROAD finished at index 53 (pass 54). The route stage took 26,268 seconds with 522,353 µm of signal wire and 291,290 router vias. The final [clock net](measured/pair/detail/final_clock.def.txt) leaves M4 at x = 173.385 µm and rejoins M4 at x = 173.817 µm. A 432 nm M2 section and two via stacks clear VSS. This supersedes the one-pitch proposal above.

The placement audit found the two intended moves among 24 SRAMs and preserved the shapes of 10,058 terminals, including supplies. VDD and VSS passed the OpenROAD connectivity check. After 38,888 fillers, extraction covered 29,265 signal nets. [KLayout readback](measured/pair/detail/geometry.json) matched DEF counts per master for 65,916 components and 327,510 via references including power routing. Each SRAM origin and orientation matched, including all four reflections. The outline is 243.648 × 64.800 µm. The GDS uses abstract cells for four SRAM types.

The table reports routed SPEF at 1 GHz in ps. Local setup and hold include I/O under the block's joint constraints. Common pin setup reserves 200 ps for neighbours.

| Corner | Local setup / hold | Internal setup / hold | Common pin setup | Slew / load failures | Macro clock slew |
|---|---|---|---|---|---|
| TT | +125.4 / +27.6 | +315.9 / +37.9 | +166.3 | 0 / 0 | 98 |
| FF | +171.2 / +14.6 | +492.0 / +27.6 | +236.0 | 0 / 0 | 86 |
| SS | −47.2 / +33.5 | −33.2 / +76.6 | +35.4 | 4 / 0 | 123 |

The [SS paths](measured/pair/detail/final_SS.log.gz) point to dm[318] under the 500 ps input budget and one internal setup endpoint, u_rq.ram.u_q.n[4], launched from SRAM read bit 72. SS slew peaks at 331.898 ps against 320 ps. The macro clock exceeds 100 ps at SS and stays below it at TT. Treat extrapolated SRAM timing as a research estimate.

In the original constraints hw_d* also matches hw_data outputs, while hd_d* matches hd_data inputs. The [directional check](directed_io.sdc) selects the indexed 2,048-bit buses and verifies the widths of the other groups without changing the time budgets. The original inputs are retained. Both sets of checks produced identical timing metrics in all three corners. The [pin plan replay](pair_windows.py) rebuilt 18 windows with the layout Tcl scripts and [checked all 10,056 signal pins](measured/pair/detail/pin_windows.json) against their required side, layer and interval. No pin was outside its window. This was the routing milestone. The completed project review is recorded below.

### Pin metal and independent connectivity

The intermediate GDS produced by the ORFS merge alone has 10,056 incomplete LEF port shapes and 2,615 ports without metal in the [first comparison](measured/pair/detail/connect_before_pins.json). The finish step in flow/all.sh runs mdrc.py pins to put the pin geometry onto the drawing layers. It drew 10,146 metal elements, including 90 power shapes, and removed 344 duplicate elements. Repeating the step made zero changes. The DEF, ODB, SPEF, LEF and gate netlist were unchanged.

The [final GDS comparison](measured/pair/detail/connect.json) finds 29,280 nets and 197,740 pins. It finds no opens, shorts, disconnected vias, stray wire pieces or missing macro supplies. Each rail is one connected piece. All 24 SRAMs are outlines with abstract pins. Connectivity covers the boundary and external wiring. The extraction count of 29,265 refers to the signal nets processed by OpenRCX and is distinct from the connectivity check's net count.

## Project acceptance on 30 December

The [project judge](measured/pair/validation/decision.txt) accepted run
**npu_hbm_end_asap7_1000_cg_pair** at a 1,000 ps period. The earlier
[route milestone](measured/pair/detail/final_route.json) records the state before
review and retains its original provisional flag. The [GDS](../../../gds/npu_hbm_end_7nm_asap7.gds.gz),
[render](../../../gds/npu_hbm_end_7nm_asap7.png) and [LEF, three Liberty models and gate model](../../../gds/views/npu_hbm_end)
all apply to the two-bank placement with the [CTS change](east_pair_pre_cts.tcl).
The selected [placement file](measured/pair/validation/npu_hbm_end_place.txt) is kept separately from the original.

| Margin at 1 GHz, ps | TT | SS | FF |
|---|---:|---:|---:|
| Setup inside the block | +315.9 | −33.2 | +492.0 |
| Hold inside the block | +37.9 | +76.6 | +27.6 |
| Setup with the common pin budget | +166.3 | +35.4 | +236.0 |
| Internal hold with additional uncertainty and spread | −0.7 | +27.5 | −4.7 |

The [independent read-back](measured/pair/validation/interface.json) matched the
10,056 signal directions and two supply names in each model. OpenROAD also
returns the 16 bus names as groups, giving 10,074 names. Each library has 14,977
timing groups. The SS macro clock transition reaches 123 ps. Four SS slew checks
fail. The separate 30 fF output experiment exceeds 100 ps at 2,746 edges at TT.
The slowest edge is 356 ps. Verify the actual load at the strip level.

The [audit](measured/pair/validation/verification.json) matches the exact parent
RTLIL for 1,945,216 directed and one million random clocks. Formal comparisons
cover 21,308 functions from RTL to synthesis and 15,622 through routing, with
two injected faults detected in each check. The [visual review](measured/pair/validation/visual_review.json)
identifies the rendered GDS by SHA-256. The router and antenna check report zero
violations. The independent 266-rule deck reports 10,572 wire markers within
the existing exception list, 8,638 inside library cells and none in the power grid.

At TT the VDD drop of 9.98 mV and VSS rise of 11.60 mV total 21.58 mV against
35 mV. The rail solve uses 89.49 mW and attributes 0 mW to the hard macros.
All 24 memories use four SRAM outlines. Recheck the macro interiors, actual
power and signal timing after integration with physical memory IP. This is
research evidence under the repository's criteria.
