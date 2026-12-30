# npu_rd_lane timing ECO at 1 GHz

The reference is the routed `npu_rd_lane_asap7_1000_cg` implementation with a configured 720 ps I/O latency and a final saved I/O clock latency of 836.6 ps. Its extracted TT setup slack is −29.1 ps and its FF hold slack is −3.3 ps.

The sizing experiments in `metrics.json` reuse the original SPEF. Changing 24 cell strengths gives +3.6 ps TT setup in that estimate. There are still 22 TT slew violations in the estimate. The last sizing pass has no FF estimate. Counts in the internal timing columns are unique failing register endpoints. These numbers do not describe the rerouted design.

The physical trial also inserts 20 signal buffers along the SRAM corridor and three hold buffers on the allocation pointer. `changes.csv` lists all changes. The two longest remaining nets cross the SRAM and need particular attention in the extracted result. The 1,000 ps clock period was retained. The two final SDC files differ in I/O clock latency, as detailed below.

## Reproduce the physical trial

Use the same OpenROAD Flow Scripts installation at `/OpenROAD-flow-scripts` and its ASAP7 NLDM libraries. The Tcl files use the project's ECO procedure with a saved checkpoint between global and detailed routing.

* Mount the reference run read-only at `/tmp/input`, its `src` at `/proj`, and `build/lay/npu_rams/rd` at `/rams`. The input requires `6_final.odb`.
* Mount this directory at `/tmp/trial`. Use an empty writable `/work` and run the commands there.

```sh
export BLOCK=npu_rd_lane NODE=asap7 CLK_PS=1000 IO_LATENCY=720 MACROS=""
export MIN_ROUTING_LAYER=M2 MAX_ROUTING_LAYER=M7
mkdir -p logs/asap7/npu_rd_lane/base results/asap7/npu_rd_lane/base
orfs=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
"$orfs" -no_init -exit -no_splash -threads 1 /tmp/trial/change.tcl &&
"$orfs" -no_init -exit -no_splash -threads 1 /tmp/trial/detail.tcl
```

The first process legalizes the changes, rebuilds guides for 86 nets and saves `lane_guide.odb`. The second checks the saved instance and net counts, checks the guides and launches detailed routing. Verify the router count in `5_2_route.json` before continuing. This trial requires fresh extraction and corner STA, formal equivalence, connectivity, geometry and supply checks before judgement. A saved guide or positive sizing estimate does not qualify as acceptance.

## Routed checkpoint

The detailed router found 1,943, 277, 232, 1 and 0 violations across the five iterations. The penultimate entry was a single M2 spacing issue. The router took 21,212.7 s. Length rose from 1,239,588 to 1,239,612 µm and via count from 476,400 to 479,849. The Tcl API returned a sentinel for total length. Both raw and normalized results are preserved in measured. The reported length comes from the final OpenROAD total, printed twice with identical via and wire counts.

Run OpenROAD on reopen.tcl with ROUTE_DB pointing at the saved 5_2_route.odb. The check matches all 24 resized cells and all 23 added buffers against changes.csv, their placement sites and 94 supply pins, all 23 split sinks and the 86 changed signal nets. It also checks placement and the presence of a database wire on each of 36,112 non-supply nets with two or more terminals. This does not establish full GDS connectivity or timing at the 1 GHz target.

Save the OpenROAD inspection output in measured/reopen.log and the SHA-256 digests of 5_2_route.odb and 5_2_route.sdc with their basenames in measured/route.sha256. Then run route.py with the original job directory, trial workspace and detailed router transcript.

## Fill and independent read-back

After inserting 92,087 filler cells, the 5_3_fillcell, 5_route and 6_1_fill databases were byte-identical. The 6_1_fill constraints match the 5_2_route constraints by SHA-256. Running reopen.tcl again on the filled database found the same 23 split sinks and drivers, 86 modified nets, 94 supply pins and 36,112 non-supply nets with at least two terminals. The logs and digests are in measured. Fresh timing and physical verification must use the repaired database.


## Extracted branches and clock reference

Run trace_splits.py with the two 6_final.spef paths in reference, trial order. It uses the shared reader in the neighbouring weight_stage_ctl_repair directory. The resistor graphs of the 23 original nets and all 46 new segments are connected. The original drivers and all sinks, including the three allocation pointer inputs, match the buffer plan. For the 20 slew repairs the total original wire capacitance on the drivers falls from 747.46 to 321.22 fF. The added branches carry 319.67 fF. Each of the 20 drivers sees a smaller wire capacitance. Both segments together account for a 14.26% reduction. This excludes pin loads. The three hold repairs have a different purpose and are counted separately in measured/rc.csv.

The original saved 6_final.sdc sets the I/O clock latency to 836.6 ps. The trial's 6_final.sdc sets it to 720 ps, matching the configuration. The clock period is 1,000 ps in both. Their final reports give 22 and 1 slew violations. The raw setup numbers combine different I/O clocks. For a fixed comparison, run fixed_budget.tcl on each 6_final.odb and 6_final.spef pair with the reference mounted under /tmp/baseline, and with the normal project TT libraries and memories. The project's signoff script independently recalculates the I/O clock from each extracted tree at each corner.

## Merged timing1 stream

Run stream.py with the merged GDS, routed DEF and ram2p_4096x128 LEF, under the same ORFS installation. Compare the resulting lane_stream.json with measured/stream.json. All 142,467 component transforms matched in the two files, including the 24 replacement cells and 23 inserted buffers. The four 4096 by 128 bit SRAM references are empty in GDS. Their LEF dimensions are 143.856 by 231.552 µm and their interfaces are present. They contain no bitcell or peripheral layout. The GDS is a research checkpoint.

Use fixed_budget.py with the reference and timing1 job directories after saving the fixed_budget.tcl logs as measured/tt-reference.log and measured/tt-trial.log. With the original saved I/O clock latency held fixed, failing internal setup endpoints dropped from 86 to one. Six output endpoints still missed this particular budget. The remaining internal violation was the ENA pin of clock gate _30452_. The 17 signal nets on this path gained 10.713 fF of wire capacitance, including 8.135 fF on net13768. Run gate_path.py on the same two job directories to recompute this comparison.

## Two routes through M7

The M7 experiment starts from timing1. The original 20 split drivers saw a reduction in wire capacitance. One additional slew failure remained at the D input of buf_wdata bit 298. The clock gate and data paths each have an accessible M3 segment near both endpoints. corridor.py reads the GDS bounds of nearby shapes. The two selected paths in metal.tcl keep the M1 terminal access coordinates and reach M7 through M4, M5 and M6. The M7 trunk for net13768 is at x=1.360 µm. Data bit 298 crosses the memory footprint on M7 at x=15.248 µm. The memory LEF obstructs M1 to M4.

Mount the timing1 result directory at /tmp/input and use a fresh writable working directory for metal.tcl. It reads the saved OpenDB, checks the two terminal pairs and writes a new 6_final.odb, DEF and extracted SPEF. Run metal_compare.py with the timing1 result directory and the working directory. The two route bodies are the only changes in the DEF. The original and replacement RC networks have the same terminals and connected resistor graphs. The via count on net13768 fell from 50 to 12 and its wire capacitance from 19.3961 to 13.7512 fF. The data route fell from 192 to 12 vias and from 27.4595 to 19.6286 fF. Plot these paths using plot_metal.py with the timing1 DEF and output PNG path.

Merge with def2stream.py using timing1's KLayout technology, RAM LEF and the same standard cells. Apply mdrc.py pins. Run metal_drc.py in separate processes on each GDS with the project flow on PYTHONPATH, passing GDS and output JSON paths. Run metal_drc.py compare with the control and trial JSON paths followed by a destination JSON. The two corridors comprise nine windows with 266 rules each. The data corridor lost 14 M4.S.5 markers. No new markers appeared in either corridor. There were 4,704 unchanged markers including cell interiors. Latch-up and full layout checks are outside this comparison.

Re-run fixed_budget.tcl with the metal result mounted under /work/results/asap7/npu_rd_lane/base. Save the log as measured/tt-metal.log and run metal_timing.py. Results at 1,000 ps with the same 836.6 ps I/O clock latency follow.

| TT measurement | Reference | timing1 | timing1 plus M7 |
|---|---:|---:|---:|
| Internal setup slack in ps | −29.096 | −18.993 | +2.241 |
| Internal setup violations | 86 | 1 | 0 |
| Internal hold slack in ps | +17.422 | +17.604 | +17.277 |
| Output setup slack in ps | −17.696 | −19.987 | −19.986 |
| Output setup violations | 6 | 6 | 6 |
| Slew violations | 22 | 1 | 0 |

The repaired clock enable path moved from −18.993 to +13.843 ps and a different clock gate is now critical. The project signoff script takes the midpoint of the extracted clock tree bounds at each corner. In TT the midpoint is 878.8 ps. TT internal setup and hold are +2.2 and +17.3 ps, with input/output setup +3.4/+22.2 ps under the block's own constraints. With 200 ps reserved for the neighbour the pin margin is +20.7 ps. TT has zero slew, load and fanout violations. The additional stress test with 5% variation, 25/10 ps clock uncertainty and 5 fF output loads gives −142.1 ps internal setup and −83.8 ps hold. All three power runs produced warning STA-2402 at the 50-pass limit. The power estimates are provisional. The fixed-clock comparison, project timing and stress test use different budgets. The full GDS rule check and both logic proofs are reported below. Standalone OpenROAD rule review and supply analysis are separate steps.


## M7 timing and connectivity

The following 1,000 ps results use the midpoint of the extracted clock tree for each version and corner. All slacks are in ps. Pin setup reserves 200 ps for the neighbouring block. Each arrow compares the original route with the M7 trial.

| Corner | Internal setup | Internal hold | M7 pin setup | Slew violations | M7 macro clock slew | M7 estimated MHz |
|---|---:|---:|---:|---:|---:|---:|
| TT 0.70 V, 25 °C | −29.1 → +2.2 | +17.4 → +17.3 | +20.7 | 22 → 0 | 24 | 1,002 |
| FF 0.77 V, 0 °C | +169.2 → +174.6 | −3.3 → +7.3 | +115.0 | 15 → 0 | 18 | 1,212 |
| SS 0.63 V, 100 °C | −502.6 → −507.6 | +11.4 → +10.9 | −111.7 | 251 → 212 | 34 | 663 |

The local timing criteria in flow/judge.py use TT setup, internal hold at all three corners, and TT signal quality. The M7 trial meets those criteria. The 2.2 ps TT setup margin is small. The SS estimate falls from 666 to 663 MHz. This layout cannot be assumed to achieve 1 GHz over the entire range. All corners have zero capacitance and fanout violations.

The M7 GDS passed the connectivity comparison against the routed netlist. The check counted 36,275 nets and 385,219 pins. VDD and VSS are each connected, all eight supply shapes on the four memory outlines have wires, and no vias lack metal. Memory internals are outside this check. All 1,509 top-level signal pins are on their planned sides. The synthesized and routed netlists agreed on 18,744 functions. Both injected changes, a constant input and a gate substitution, were detected. The saved RTL comparison covered 1,945,216 directed and 1,000,000 random clocks without differences. It is reused because both job snapshots have identical RTLIL, synthesis and source hashes.

The regenerated LEF matches the timing1 LEF byte for byte. All three Liberty models were reloaded in OpenROAD. Each has the same 740 inputs and 769 outputs as the LEF, plus two supplies and 18 bus groups. Each model has 2,201 timing groups. Run metal_models.py with the original job and experiment directories to verify the models. Run metal_audit.py with the original job, timing1 job and experiment directories to regenerate measured/metal_audit.json. The status of each corner indicates whether the entire signoff log, including power, was available.

## Full-block report comparison

After the full rule check, run metal_full.py with the original check directory, the M7 check directory, an output directory and flow/judge.py. Both complete sets of 170 windows must have 266 rules, and the KLayout marker counts must match both JSON breakdowns. The script compares rule, origin, exact serialized geometry and multiplicity. Different ordering of an edge pair can produce one removal and one addition. The comparison includes all changes from the original route through timing1 and M7. It keeps the nine project-specific spacing exceptions in the table and lists wire rules outside those exceptions separately. The nine local M7 windows compare timing1 with M7 only.


## Physical verification on the merged M7 stream

The 170-window GDS check loaded all 266 ASAP7 rules. There were 25,591 markers inside cells, zero on the supplies, and 9,652 attributed to wires. All wire rules are on the existing project exception list. The original route had 9,576 wire markers, so this represents a net increase of 76 over the complete series of changes. Comparing serialized marker geometries, 9,513 wire markers matched, 63 disappeared and 139 appeared. The separate comparison between timing1 and M7 found 14 fewer local M4 markers. The [full-block results](measured/metal_full_delta.json) and the [two local corridors](measured/metal_drc.json) have different baselines.

The RTL-to-synthesis proof compared 27,085 functions with 6,424 matched flip-flops and 165 resolved clock gates. Both the gate substitution and the constant input were detected. The separate synthesis-to-route proof compared 18,744 functions and detected both of its injected changes. Test reuse is recorded in [the experiment audit](measured/metal_audit.json).

Run metal_visual.py on the merged GDS and an empty output folder for the block overview and four M6 to M7 transitions. Run metal_trunks.py with the same GDS followed by a JSON path. KLayout found uninterrupted 32 nm wide corridors over 98.240 and 125.056 µm. The four 32 by 32 nm V6 cuts lie entirely in M6 and M7. The check found no other V6 or V7 cut intersecting these trunks.

The terminal placement and connectivity were checked again using the final OpenDB. To reduce temporary memory, metal_check_input.tcl writes a separate database without global guides. Its serialized DEF must be byte-identical to the original M7 DEF before running metal_route_check.tcl. The actual delivered GDS, clock model and parasitic data always come from the original trial. The optional prefill switch operates only on the in-memory copy.

## R2 clock enable routing and physical recheck

Use [the R2 reports](measured/spacing) for the second physical change. The earlier 170-window report, timing tables and M7 pictures above refer to the first M7 stream.

The integrated standalone route check exceeded the available memory. The interrupted attempts provide no marker counts. The replacement procedure keeps the entire physical block in OpenDB and uses metal_bands.tcl with STRIPES=48 and a list of STRIPE_IDS. It checks integer database coordinates across the full width of 158,976 nm. The 48 adjacent bands together cover the height of 1,021,248 nm. Each interior edge has 1,200 nm extra coverage on its side. The OpenROAD sources at 51b519df38 document the [box selection](https://github.com/The-OpenROAD-Project/OpenROAD/blob/51b519df38/openroad/drt/src/TritonRoute.cpp) and [marker filtering](https://github.com/The-OpenROAD-Project/OpenROAD/blob/51b519df38/openroad/drc/src/gc/DRCCheck.cpp). The read-back includes all 142,467 instances and both supply nets. A run counts only after a successful exit, end-of-run checks, completed stripe messages and report hashes. metal_band_report.py keeps the full-block violation field empty until every stripe is present.

Four regions covering both endpoints of each modified net produced 153 markers with the original series representation, concentrated at the two descending via stacks. A separate 49-band run reproduced both nonempty reports byte for byte. In the [TritonRoute parser](https://github.com/The-OpenROAD-Project/OpenROAD/blob/51b519df38/openroad/drt/src/io/io.cpp), the starting layer is taken from the path record. A continuous up-and-down series path can be misread on the descending half. To isolate this, metal_paths.py and metal_paths.tcl rebuild exactly the same per-net segments, via masters, coordinates and M2 patch as separate native path records. The DEF text outside those routes is identical. The two physical control streams differ only by timestamps and six reversed symmetric paths. Both have 1,465,287 elements. The four control reports contain two M6 spacing markers between net13768 and VSS. The original series representation is superseded for this check.

The adjacent M6 track was occupied. metal_spacing.py moves the horizontal segment by two tracks, from y=429.520 to 429.392 µm. The clearance at x=1.360 µm increases from 44 nm to 172 nm. The vertical M5 segment gains 128 nm and M7 loses 128 nm. metal_stream_compare.py checked all 8,766,539 GDS records in each stream. The only geometrical changes are three wire paths and two via references. The same four regions are now clean. See [the stripe table](measured/spacing/shifted/stripes.csv) for coverage. Additional OpenROAD stripes, the independent ASAP7 deck, timing at three corners and both power rails have separate results.

Starting from the saved R2 database, metal_extract.tcl extracted 36,135 nets. Capacitance on net13768 is 13.6599 fF versus 13.7512 fF in the first M7 version. The data path stays at 19.6286 fF. The GDS comparison to the routed netlist found 36,275 connected nets and 385,219 pins, no supply opens, and no vias without metal. All 1,509 signal pins match the side plan. metal_revision.py checks the hashes supporting reuse of the original logic proofs, including the identical netlist and RTL. At 1 GHz the R2 TT setup and hold are +2.2 and +17.3 ps. TT slew and load violations are zero. Under the additional variation test the internal margins remain −142.1 and −83.8 ps. All four memories are still outlines. See [the measured summary](measured/spacing/summary.json) for the completed checks.

## R2 post-route timing at 1 GHz

The R2 timing logs use the extracted R2 SPEF and the same constraints at all three corners. The 200 ps budget for neighbouring blocks applies to the pin column. Margins are in ps.

| Corner | Internal setup | Internal hold | Pin setup | Slew violations | Estimated MHz including pins | Strict setup | Strict hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| TT | +2.2 | +17.3 | +20.7 | 0 | 1,002 | −142.1 | −83.8 |
| FF | +174.6 | +7.3 | +115.0 | 0 | 1,135 | +60.9 | −76.4 |
| SS | −507.6 | +10.9 | −111.7 | 212 | 663 | −699.3 | −120.2 |

The SS setup and transition times miss 1 GHz. The project uses TT setup and all three hold checks. The extra uncertainty and variation tests expose additional risks. Power estimates carry STA-2402 because activity propagation stopped after 50 iterations.

Each [read-back of the timing views](measured/spacing/metal_interface.json) covers 740 inputs, 769 outputs, VDD and VSS, with 2,201 timing groups. The design-read regression on the identical input RTLIL covers 135 registers and all outputs for 1,945,216 clocks. This is one directed test.

Run metal_band_report.py with the R2 parent directory. Then run metal_revision.py and metal_ready.py, each with the original M7 directory, the R2 directory and the timing1 run. The [isolated review](measured/spacing/precheck.json) uses the project judge without modifying its inputs, record or queue. It withholds routing metrics until all 48 overlapping checks have completed. The missing evidence list records that requirement explicitly. The [visual review](measured/spacing/visual_review.json) covers the specific GDS and seven image hashes. Changing any of these requires further inspection.

## R2 design-rule checks

The independent [170-window check](measured/spacing/metal_full_drc.json) used all 266 rules. Compared to the first M7 stream, every marker matched in rule, region, geometry and multiplicity. See the [per-rule comparison](measured/spacing/from_m7/metal_full_delta.csv). The supplies have zero markers. Wires have 9,652 markers, all under the existing router exceptions in flow/judge.py. Cells have 25,591 internal markers. The complete result is 35,243 markers. This deck has different coverage from OpenROAD.

For the separate OpenROAD check, all invocations read the complete database. Each of 48 root intervals is 21,276 DBU high. When a dense region exceeds available memory, submit twice the partition count with indices 2i and 2i+1 in fresh processes. Each includes a 1,200 DBU halo on each interior side. Run metal_band_report.py join with the R2 directory, parent index and parent partition count. A parent checksum list is created only if both checks terminate normally, cover adjacent cores with exactly 2,400 DBU of overlap and match the same source and database. The summary counts completed root intervals. Each row in shifted/stripes.csv represents one actual child or unsplit interval. Incomplete attempts are excluded. Shared markers use maximum within-window multiplicity.

## R2 route coverage result

[All 48 regions](measured/spacing/shifted/report.json) completed with zero OpenROAD markers. This required 50 successful box checks. Regions 23 and 24 each used two halves. The [coverage table](measured/spacing/shifted/stripes.csv) spans 0 through 1,021,248 DBU with 2,400 DBU overlap at every interior boundary. The enclosing OpenDB was intact for all calls. Its M2 to M7 signal wirelength totals 1,239,581.3 µm. This result is separate from the marker list of the 266-rule deck.

The KLayout overview and four transitions show a vertical M7 corridor on each path, meeting M6 at its endpoints. The side routing is dense, with the main strip of logic near the centre. The gap view and GDS coordinates identify a 172 nm clearance on the upper clock connection. The SRAM regions contain only external connections and outlines.

## R2 supply solve

The first VSS attempt stopped at the shared memory limit with 2,108 MiB in the trial and 15,552 MiB of anonymous memory overall. The [attempt log](measured/spacing/first-limit.log) is evidence of an interruption only. It produced no voltage report. The successful retry used the same extracted ODB, SPEF, memory models and 1,000 ps constraints. Two separate runs of flow/drop.tcl used DROP_RAIL set to VSS and VDD. Only complete reports were combined with flow/drop_rails.py. The prior layout's voltage results are separate.

### Project acceptance of R2 on 29 December

The [unmodified project judgement](measured/spacing/decision.txt) accepted npu_rd_lane_asap7_1000_cg_m7r2. The [two-rail report](measured/spacing/metal_drop.json) records VDD 6.93 mV and VSS 7.19 mV. The 14.12 mV total is below 35 mV at TT and 1 GHz. Modeled power is 51.75 mW, of which 0 mW is attributed to the four SRAM abstracts. Actual SRAM power and internal geometry remain outside the check.

TT setup is +2.2 ps. The independent 266-rule check found 9,652 wire markers, all within the existing project exceptions, with zero on power. SS setup is −507.6 ps with 212 transition violations. The stronger uncertainty and loading test at TT also misses timing. Use the [released GDS](../../../gds/npu_rd_lane_7nm_asap7.gds.gz) and the [matching interface views](../../../gds/views/npu_rd_lane).

The [typical ORFS model](measured/spacing/parent_model.json) was generated from the R2 ODB, SDC and SPEF. The regenerated LEF matched the accepted LEF byte for byte. OpenROAD read back all 1,509 signal pins, both supplies and 18 buses. The typical model contains 2,201 timing groups and is used by the npu_flash_end global router.
