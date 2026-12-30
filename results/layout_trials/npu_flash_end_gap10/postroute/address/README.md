# Alternate read lane for npu_flash_end

**Trial status.** The accepted R2 lane, the parent R2 GDS and the project approval list remain unchanged. All timings below use a 1,000 ps clock. The [measurements](measured/summary.json) identify each file by SHA-256. The lane GDS contains four abstract ram2p_4096x128 SRAM instances. Their internal metal and devices are absent.

## Two physical write-address edits

The write register, buffer chain, pin anchors, power grid, placement, Verilog and constraints stayed fixed. [plan.py](plan.py) emits the new paths, [replay.tcl](replay.tcl) asserts both terminal pairs before replacing their routes and [compare.py](compare.py) verifies the DEF records and all unmodified text. The long routes use M6 and M7. A regenerated control stream matched the 8,766,539 records of the original GDS except for header timestamps.

| Net on wr_o[128] | Length in µm | Vias | Extracted capacitance in fF | TT stage delay in ps |
|---|---:|---:|---:|---:|
| net18464, wire18467/Y to wire18466/A | 160.494 → 158.568 | 60 → 18 | 27.1459 → 19.2455 | 111.555 → 60.999 |
| net25178, wire25180/Y to pb_253/A | 241.398 → 241.398 | 14 → 16 | 44.7154 → 26.0811 | 181.355 → 102.330 |

OpenRCX re-extracted 36,135 nets. At a 20.7 fF output load, the TT register QN arrival was unchanged at 894.801 ps. The maximum output arrival fell from 1,389.817 to 1,260.792 ps and the minimum from 1,307.563 to 1,187.647 ps. A shorter minimum delay warrants a hold check. The new child has TT setup +2.3 ps and TT/FF/SS internal hold +17.3/+7.3/+10.9 ps. Its SS internal setup remains −507.6 ps with 212 transition violations. [characterize.tcl](characterize.tcl) reuses the project script through Liberty generation and the common pin checks. The separate 30 fF and power diagnostics are outside this stage.

## Parent with fixed extracted routing

All four read lanes use the new corner models. The other two macro views, top-level extracted RC, clocks and constraints are held fixed. [measure.py](measure.py) checks 808 lane-to-link and 2,224 link-to-lane endpoints in each direction of timing analysis at every corner. The counts below cover all internal paths.

| Corner | Internal setup in ps | Internal hold in ps | Negative setup endpoints | Negative hold endpoints | Lanes with an allowable shift |
|---|---:|---:|---:|---:|---:|
| TT | −219.0 → −134.7 | −90.8 | 16 → 14 | 873 | 1 → 4 |
| FF | +56.5 → +117.0 | −92.3 | 0 → 0 | 944 | 4 → 4 |
| SS | −761.4 → −625.5 | −147.7 | 1,456 → 1,456 | 988 | 0 → 0 |

The TT interface now limits on wr_v_o. The link clock can move later relative to each lane by 134.66–154.44, 83.53–187.41, 68.89–116.48 and 72.90–97.26 ps respectively under the fixed-delay assumption. The [endpoint calculation](../window.py) excludes the rest of the clock tree and other interfaces from these intervals.

## Separate parent clock screens

[Site checks](clock/sites.py) and [in-memory substitutions](clock/review.tcl) test same-size replacements with unchanged terminal nets, positions and orientation. They check existing V1 centres against the replacement pin shapes. This is insufficient to certify via enclosures, placement, connectivity or physical rules. These screens reuse the parent SPEF. Neither plan is in the exported GDS.

| Screen | Corner | Internal setup / hold in ps | Negative setup / hold endpoints |
|---|---|---:|---:|
| Eight cells on lane branches | TT | −24.7 / −100.9 | 7 / 359 |
| Nineteen cells on lane and receiving branches | TT | −24.7 / −18.2 | 6 / 46 |
| Same nineteen cells | FF | +149.8 / −49.4 | 0 / 383 |
| Same nineteen cells | SS | −532.1 / −95.5 | 1,271 / 206 |

The [clock comparison](measured/clock/summary.json) shows 42 TT hold failures on the return to lane 3 and four on the adapter-to-link path. At FF, 364 of 383 hold failures are on returns to lanes 1–3. At SS, the largest hold deficit is on adapter pl_data[1469] to the link. The project requires TT setup and internal hold at all three corners. The screens fail those requirements.

## Physical checks of the address-only variant

[The GDS connectivity check](measured/connect.json) matched 36,275 nets and 385,219 pins with no unconnected vias. VDD and VSS each form a single network. [Pin sides](measured/sides.json) matched for all 1,509 signals. The project mdrc engine ran the ASAP7 deck and project rules over all 170 windows, with 266 rules reported. Comparing the rule, origin, geometry and multiplicity of all 35,243 markers against R2 gave [zero additions and zero removals](measured/drc_delta.json). There are 25,591 cell markers, 9,652 wire markers in the project's accepted spacing classes and zero power markers. This result depends on the project exceptions. It does not establish foundry sign-off.

## Second lane trial with write-valid routing

[The additional trial](measured/valid.json) preserves both address edits and replaces exactly two more nets using [extend.py](valid/extend.py) and [the guarded replay](valid/replay.tcl). The first of these two nets retains its original length with a different metal assignment. Both use new M6 and M7 segments.

| Net on wr_v_o | Length in µm | Vias | Extracted capacitance in fF |
|---|---:|---:|---:|
| net18656 | 166.788 → 166.788 | 10 → 12 | 31.9756 → 16.7926 |
| net21481 | 186.476 → 180.006 | 56 → 22 | 31.5894 → 22.6927 |

The second GDS passed connectivity and pin-side checks. At TT the lane still has +2.3/+17.3 ps internal setup/hold and +20.7 ps common pin setup. With the original parent clock cells, wr_v_o setup improved by 84.29, 84.37, 84.11 and 82.90 ps on lanes 0 to 3. All four wr_o[128] slacks remained identical to the first variant. Parent TT internal setup moved from −134.7 to −96.2 ps, with 11 negative endpoints. Internal hold stayed at −90.8 ps with 873 negative endpoints. The worst setup path is again wr_o[128] from lane 0. The TT-only comparison is extended below with separate cross-corner and GDS checks.

Screening the same nineteen clock changes with the second model gives TT setup/hold of −16.9/−18.2 ps at 5/46 negative endpoints. Four of the five setup failures start on u_link/xs[37] and end on clock-gate enables. The remaining one is lane 3 wr_o[128] to u_link/wr_a[3] at −13.39 ps. The [second comparison](valid/compare_tt.py) compares the exact substitution list and all 6,064 maximum and minimum lane-interface paths. The two physical streams contain the unmodified child clocks. Neither includes the proposed parent clock substitutions.

## Clock gate input trace for the next repair

[The enable paths](measured/clock/enable.json) match the TT endpoints to the original parent netlist and verify all driver and load pins on 14 extracted nets. Each branch has nine combinational stages. Both share the first four. The first buffer, _13169_, drives eight inputs through _04185_ and has the highest extracted wire capacitance of these nets at 9.689 fF. This identifies a location to test. It does not rank total cell delays.

[The placement check for candidates](measured/clock/landing.json) found that all six BUFx2 drivers have a decoupling cell immediately to their right. BUFx3, BUFx4 and BUFx5 preserve the existing input and output via centres on the LEF rectangles if the origin stays fixed. All are wider than the current master. A physical edit would require fitting the decoupling cells and checking power, pin enclosure, routing and extracted timing again. No enable driver was changed here.

## OpenROAD route verification of the first trial

The [standalone detailed-route checks](measured/route_checks.json) covered x = 0–158.976 µm and y = 0–1,021.248 µm on the complete address-only database. There are 46 full-width strips of height 21.276 µm and four half-height strips, each extended 1.2 µm at its internal edges. The 50 core regions cover the die without a gap. All reports were empty, all placement checks passed and the database remained fully routed. [The coverage reconciliation](physical.py) verifies the database digest and each report before accepting the coverage. These tests are independent of the project mdrc comparison.

## Second lane physical and timing results

The [second GDS comparison](measured/valid/drc_delta.json) matched every marker against the same accepted R2 reference used for the address-only test. The 170 windows cover 266 rules. There were no new markers. Two wire edge markers of type M4.S.5 disappeared near x = 3.809 µm and y = 921.24 µm. The remaining 35,241 markers include 25,591 from cells and 9,650 wire markers within the project exceptions. The power marker count was zero. The separate full-die OpenROAD scan is tracked independently.

[Measured timing](measured/valid/summary.json) uses extracted lane models at 1 GHz and the unmodified parent clock network for the following table. All entries are internal worst slacks in ps. The child slow corner also has 212 slew violations.

| Corner | Lane setup | Lane hold | Parent setup | Parent hold |
|---|---:|---:|---:|---:|
| TT | +2.3 | +17.3 | −96.2 | −90.8 |
| FF | +174.6 | +7.2 | +174.5 | −92.3 |
| SS | −507.6 | +10.9 | −625.5 | −147.7 |

## Parent clock trials

The [site analysis](clock/branches.py) compares placement, pin access and cell logic at three corners. One CSR site, cp_d_csr_26, misses the original input via centre and is excluded. The other 28 sites include two chains of four inverters. Each chain preserves overall polarity. All six intermediate nets have exactly one sink in the DEF, netlist and [extracted network](measured/clock/pair_nets.json). These tests use the prior parent extraction.

| Variant | TT internal setup / hold (ps) | Negative setup / hold endpoints |
|---|---:|---:|
| 19 clock substitutions | −16.9 / −18.2 | 5 / 46 |
| [28 substitutions](measured/clock/paired.json) | −14.2 / −24.9 | 4 / 44 |
| [30 substitutions](measured/clock/matched.json) | −14.2 / −18.2 | 4 / 28 |
| [31 substitutions](measured/clock/capture_timing.json) | −14.2 / −18.2 | 4 / 4 |

All 3,032 link and lane interface endpoints met both TT checks in the 28-cell trial. This exposed 40 hold failures between lanes and receiving registers. Two additional changes to band 1 and band 2 fixed 16. The [clock trace](measured/clock/capture.json) found that all 24 remaining lane 1 endpoints were clocked through cp_d_band0_42. Advancing that branch cleared those holds. The remaining failures were four setup paths to clock gate enables and four holds from the adapter to the link.

## Local physical clock change

[The physical trial](trunk/route.tcl) replays all 31 substitutions on a separate extracted parent database, then replaces the single 1.620 µm cp_b7 clock buffer with BUFx4f, HB3xp67 and BUFx12 in series. The original input and output via centres stay at the edges of the same slot. The link taps the prior stage. The delayed branch serves both the adapter and CSR.

[The readback](trunk/audit.py) checked all 15,068 original logic and macro instances, the two added buffers, the four new via locations, and the attached cells on the four relevant SPEF nets. The two 54 nm M2 links have extracted wire capacitances of 0.006716 fF and 0.007124 fF. Placement passed with 358,597 instances. OpenRCX extracted 29,227 nets. [Three local routing checks](measured/trunk/summary.json) cover the clock substitutions and shared branch. All reports were empty. The [merged parent stream](measured/trunk/stream.json) matches the DEF by master count for 358,597 placed cells and 558,362 via references. All six macro positions and orientations agree. The four lane instances reference the new cell. [Readback](trunk/child.py) sorted whole GDS elements including coordinates, properties and duplicates. The [digest](measured/trunk/child.json) of all 1,445,012 elements matches the second lane and differs from the accepted R2. The SRAM interiors remain abstract. The GDS and layout archive hashes are in the [physical report](measured/trunk/summary.json).

| 1 GHz corner | Internal setup / hold (ps) | Negative endpoints, setup / hold | Slew failures |
|---|---:|---:|---:|
| TT | +11.0 / +18.7 | 0 / 0 | 171 |
| FF | +152.9 / −23.4 | 0 / 86 | 55 |
| SS | −440.8 / −7.6 | 443 / 1 | 2,652 |

The project checks setup at TT and hold at all three corners. With 20% of the clock period reserved at each interface, [TT pin setup](measured/trunk/rules.json) is +123.2 ps. With the block's own constraints, TT input setup is −117.4 ps. The [slew audit](trunk/slew.py) joins each of the 171 pins to a distinct DEF net and to the driver and receiver in SPEF. There are 85 inverter outputs, 58 register inputs and 28 inverter inputs. The worst transition is 480.954 ps, above the 320 ps limit. Full routing and physical checks, formal equivalence, power and timing closure remain outstanding.

## Follow-up data-path trials

The [return analysis](measured/trunk/ff_returns.json) traces 75 of the 86 fast-corner hold violations to lanes 2 and 3. Of the 75 paths, 35 connect directly. Nine buffered paths permit exchanging one BUFx2 for an HB2xp67 while keeping the via centres on the same pins. In the [fixed-parasitic trial](measured/trunk/hold_trial.json), eight of these paths passed and the worst remaining FF hold slack was −23.2 ps. All 3,032 interface endpoints per direction of timing analysis were compared before and after. No other interface slack moved by more than 0.001 ps.

The [inverter plan](trunk/drive_plan.py) identifies 66 of the 85 inverter outputs where an extra 54 nm site is available by replacing a filler or decap to the right. INVx2 has the same A and Y rectangles as INVx1. Any change in decoupling requires a fresh power check. These two data-path experiments are separate from the distributed clock trial GDS.

The [physical data trial](measured/trunk/drive_summary.json) kept all 15,070 logical instances connected and all 29,227 signal routes byte-identical. The 66 wider inverters and nine delay substitutions passed placement. The VDD and VSS terminal lists each gained 131 connections to replacement fillers and decaps. Of four local checks, the initial lane 2 check reported [two M1 markers](measured/trunk/drive_lane2.drc). The output pin at the two delay cells covered only 14 nm of the 18 nm VIA12 metal width. On net3232 and net3976, [a local M1 extension](trunk/landings.tcl) covers the missing 4 nm. [Readback](measured/trunk/landings.json) preserved all 25 original DEF path records of the two nets and matched the rest of the DEF by SHA-256. Rechecking the same lane 2 box returned zero markers. The [revised DEF](measured/trunk/drive_def.sha256) is separate from the clock GDS and requires fresh extraction. Timing under drive_summary.json applies before the M1 extensions.

On the re-extracted drive trial before extending M1, TT internal setup and hold stayed at +11.0 and +18.7 ps. The [slew comparison](trunk/drive_read.py) found that all 66 upsized inverter outputs met the transition limit. Seven previously clean inputs exceeded the limit, reducing the total from 171 to 112. These comprise 58 register inputs, 35 inverter inputs and 19 inverter outputs.

After the 75 substitutions and fresh extraction, FF internal setup and hold were +152.9/−23.2 ps with 78 hold violations. Their endpoint pairs match the fixed-parasitic screen. This FF result precedes the M1 extensions.

### Extraction after the M1 repair

[The second extraction](measured/trunk/m1_summary.json) covers 29,227 nets in the same DEF as the two M1 repairs. [The audit](trunk/pad_review.py) compares the entire SPEF except for its date and checks that the two patched nets still reach their original loads. Every reported interface slack, failing internal endpoint, slew and load record agrees with the previous drive trial at TT, FF and SS. FF hold is −23.2 ps at 78 failing endpoints. SS has 443 setup and one hold failure. The parent GDS for the earlier clock trial excludes the data changes.

### Long horizontal data wires

The [site scan](repeaters/plan.py) uses the checked DEF and the 112 failing TT pins. It found 49 register inputs and 24 inverter inputs where a 1.188 µm buffer fits a decap footprint directly under a horizontal M2 segment. [Insertion](repeaters/insert.tcl) keeps the launch pin on the original net and drives the same receiver from the new buffer output. Each cut removes 1.134 µm of M2 and adds two M1–M2 vias. The [independent comparison](repeaters/review.py) checks the unaffected DEF records, all replaced wires, power pins and individual Verilog connections. It also checks extracted resistor connectivity and any new slew violations when the respective stage finishes.

[The first physical result](measured/west/summary.json) has 358,662 cells and 15,143 logical instances. The other 29,154 signal nets match the M1 trial exactly. The 73 cuts remove 82.782 µm of M2 and add 146 vias. Each local check can run [in its own OpenROAD process](repeaters/check_one.tcl) to bound peak memory. The trial consumes 73 decaps. It still requires power, timing, physical and equivalence review.

[The lane check](measured/valid/route_checks.json) covered the full 158.976 × 1,021.248 µm read-lane database in 50 bands with 1.2 µm overlaps on either side. All reports were empty. This check covers the child. The complete parent still needs a separate physical review.

The 73-buffer version retained internal TT setup/hold of +11.0/+18.7 ps. The 112 TT slew failures fell to 39. Every targeted endpoint passed and there were no new violations. The same change reduced FF slew failures from 55 to 8. FF hold still has 78 failing endpoints at −23.2 ps worst slack. Internal SS remains at −440.8/−7.6 ps with 443 setup failures and one hold failure. The new SS slew count is 2,494. The common TT input/output rule gives +123.2 ps, while the block-specific input constraint gives −117.4 ps.

[The M4 site scan](repeaters/m4_sites.py) considers the remaining 11 inverter inputs and nine register inputs. Each candidate uses two sets of M1 to M4 vias and short M2 and M3 connections to the original M4 run. The 19 other failing TT pins are inverter outputs. Candidate sites carry no credit for DRC or timing.

### M4 repeater trial and corrections to two M2 connections

The [20-buffer database](measured/upper/summary.json) preserved 29,280 other signal routes and 358,662 placements. Nine registers and eleven inverter inputs gained buffers. The M4 segments shortened by a total of 20.988 µm. Two stacks at each site added 120 vias. Two pairs of nearby M2 tips each caused three end-of-line markers. The [first inverter report](measured/upper/inverter.drc) and [first register report](measured/upper/register.drc) identify the two gaps.

The [local correction](repeaters/end_gap.tcl) moved the output taps of upper_015 and upper_004 by 72 and 36 nm. The correction adds a net 36 nm of M3. [DEF verification](repeaters/gap_review.py) checked the other 29,318 signal routes, all placements, power nets and terminals. The logic netlist and constraints match the first M4 trial byte for byte. Both local DRC boxes returned empty reports after the change. The temporary check database omits distant passive cells beyond a 10 µm halo. The [re-extracted trial](measured/adjusted/summary.json) uses the complete database, including those cells, for the 29,320-net SPEF and the timing runs.

| 1 GHz | Internal setup / hold (ps) | Failing setup / hold endpoints | Slew violations after 73 buffers | Slew violations after 93 buffers |
|---|---:|---:|---:|---:|
| TT | +11.0 / +18.7 | 0 / 0 | 39 | 19 |
| FF | +152.9 / −23.2 | 0 / 78 | 8 | 0 |
| SS | −440.8 / −7.6 | 443 / 1 | 2,494 | 2,456 |

The block-specific TT input setup is −117.4 ps. Output setup is +19.1 ps. This trial needs full physical checks, formal equivalence, a power review after removing 93 decaps and a new GDS. It carries no acceptance credit.

[Output candidates](measured/port_sites/plan.json) cover the 19 remaining TT inverter outputs. Fifteen long segments are on M6 and four on M4. The [site screen](repeaters/ports.py) keeps the original port and M7 geometry on the output side and assigns a new internal wire to the inverter. These are geometric candidates only.

### Output routing and 112 total buffers

The [output trial](measured/ports/summary.json) added 19 buffers at the sites above. The port and M7 geometry stayed fixed at each output and 29,301 other signal nets kept their routes. Two local checks covered 11 southern and eight northern sites with zero markers. Extraction covered 29,339 nets. Driver-side capacitance fell on all 19 paths, from a mean of 32.40 to 16.39 fF.

| Corner | Internal setup / hold (ps) | Setup / hold failures | Slew before | Slew after | Load failures |
|---|---|---|---|---|---|
| TT | +11.0 / +18.7 | 0 / 0 | 19 | 0 | 0 |
| FF | +152.9 / −23.2 | 0 / 78 | 0 | 0 | 0 |
| SS | −440.8 / −7.6 | 443 / 1 | 2,456 | 2,448 | 0 |

TT slew failures fell in stages from 171 to 112, 39, 19 and zero. At SS, 14 markers disappeared and six were introduced. TT input and output setups under the block's constraints remain −117.4 and +19.1 ps. Common TT pin setup is +123.2 ps. The parent needs full physical checks, equivalence, power integrity with 112 fewer decaps and a new stream. Older GDS files describe earlier trials.

Of 78 FF hold endpoints, 67 run from link to lanes, including 61 to lane 3 and six to lane 2. The [pin access search](measured/hold_taps/plan.json) found 35 direct paths and screened 40 buffers on 25 paths. The [timing probe](measured/hold_taps/hold_trial.json) changed one buffer on each of those 25 paths with the existing SPEF. It removed 23 violations without adding any at FF. The 55 left include the worst path, still −23.2 ps. These substitutions require new pin access and re-extraction before taking physical credit.

### Physical follow-up on the 25 FF substitutions

The [new layout measurements](measured/delay25/summary.json) confirm that
[25 changes](repeaters/insert_hold.tcl) kept the original site, orientation,
power nets and signal endpoints. The Y via moved by 36, 54 or 72 nm on the
selected nets. The 29,314 unaffected signals match the earlier DEF. The total
route length increased by 1.512 µm. The [two local checks](repeaters/hold_window.tcl)
returned zero markers around six west and nineteen east replacements.
OpenRCX re-extracted 29,339 nets.

| Corner | Internal setup / hold (ps) | Setup failures | Hold before | Hold after | Slew failures |
|---|---:|---:|---:|---:|---:|
| TT | +11.0 / +18.7 | 0 | 0 | 0 | 0 |
| FF | +152.9 / −23.2 | 0 | 78 | 55 | 0 |
| SS | −440.8 / −7.6 | 443 | 1 | 1 | 2,448 |

This experiment removes 23 FF hold violations with zero new ones.
The worst FF path still runs from u_link/r_user[33] through wire1586 to
lane 3 r_user[6]. Of the 55 remaining failures, 35 are direct link-to-lane
nets and nine are buffered paths to lane 3. Three connect registers in
the read logic and eight run from configuration registers to the adapter.
Full physical sign-off remains open. The older GDS predates these substitutions.

### Return paths through the gap above lane 3

This [routing experiment](measured/returns42/summary.json) addresses the 35
direct and seven of the nine buffered paths that missed FF hold after the
25 substitutions. Each [selected slot](measured/returns42/plan.json) is a
1,188 nm decoupling cell replaced by two 378 nm HB4 delay cells between
two 216 nm decoupling cells. No clock changes were made. The [DEF and
netlist audit](repeaters/return_review.py) verified all 126 split nets and
the 29,297 unaffected signals. The 358,788 components passed placement.
The local 84 × 12 µm box has zero routing markers. OpenRCX extracted
29,423 nets. The three corners reuse identical lower-level models.

| Corner | Internal setup / hold (ps) | Setup failures | Hold failures | Slew failures |
|---|---:|---:|---:|---:|
| TT | +11.0 / +19.9 | 0 | 0 | 0 |
| FF | +152.9 / −4.0 | 0 | 13 | 0 |
| SS | −440.8 / −7.6 | 443 | 1 | 2,452 |

All 42 targeted hold endpoints cleared at FF with no new failures. Eight
configuration bits, three read registers and two inbound signals on lane 3
remain. The worst FF endpoint is bit 33 in the read logic on lane 0.
TT common pin setup stays at +123.2 ps, and the local input requirement
misses by 117.4 ps. At SS two delay outputs and their two receivers add four
slew violations. The new outputs drive lane 3 r_user[4] and r_user[5].

This version still needs full routing, rail and logic checks and a fresh GDS.
Re-evaluate the reduction in decoupling capacitance. Internal hold in all
three corners is a project requirement.

### Fast-corner control and return paths

The [fixed-route screen](measured/control13/summary.json) used the previous
SPEF to assess 13 gate substitutions. Eight configuration inverters shrink
from INVx1 to INVxp33. Three read inverters change from INVx3 to INVx1.
Two output drivers from the preceding 42-path trial change from HB4xp67
to BUFx4. These substitutions left two FF hold failures in the screen.

The [routed trial](measured/control15/summary.json) also adds two delay
cells on each of the remaining two paths, using two M7 segments. The
[edit script](repeaters/controls/insert_returns.tcl) retains all 13 gate
locations, fills three 108 nm gaps and adjusts eight pin connections.
The first attempt left one [M6 spacing marker](measured/control15/east-before.drc)
next to VDD. Moving the horizontal segment and the two vias from y = 1,102.672
to 1,102.736 µm removed that marker. The eastern, control and read regions
all passed [local DRC](repeaters/controls/return_window.tcl).

The [audit](repeaters/control_review.py) compared 29,413 unaffected signal
routes byte for byte, checked the 14 edited nets against the new SPEF,
and compared placement, explicit rail connections and Verilog connectivity.
There are 358,797 components, 15,270 logic instances and 29,427 extracted
signal nets. No clock edits were made.

| Corner | Internal setup / hold (ps) | Setup failures | Hold failures | Slew failures |
|---|---:|---:|---:|---:|
| TT | +11.0 / +20.1 | 0 | 0 | 0 |
| FF | +152.9 / +0.1 | 0 | 0 | 0 |
| SS | −440.8 / −7.6 | 443 | 1 | 2,448 |

All 13 prior FF hold failures cleared. FF hold has little margin. TT common
pin setup remains +123.2 ps and local I/O setup remains −117.4 ps.
The SS hold miss is the data bit 1469 path from the adapter to the link.
Full-chip checks, equivalence, power and the updated GDS remain open.

### Adapter hold repair and trial GDS

[This branch](measured/adapter1/summary.json) changes one data net between the
adapter and the link. The [plan](measured/adapter1/plan.json) replaces a
1,188 nm DECAPx10 by a 756 nm DECAPx6, a 216 nm HB1 delay cell and a 216 nm
DECAPx1 on the same row. It splits the M5 connection on bit 1469 and adds
270 nm of wire. The [post-route audit](repeaters/adapter_review.py) checks
the resulting two electrical paths, compares all 29,426 other signals,
and verifies the original logic after collapsing the single added buffer.
A 7 × 14.5 µm check around the route has zero markers.

| Corner | Setup / hold, internal (ps) | Setup failures | Hold failures | Slew failures |
|---|---:|---:|---:|---:|
| TT | +11.0 / +20.1 | 0 | 0 | 0 |
| FF | +152.9 / +0.1 | 0 | 0 | 0 |
| SS | −440.8 / +5.8 | 443 | 0 | 2,448 |

Extraction covers 29,428 signal nets. No new setup or slew failures appeared.
At 1 GHz the common pin setup budget has 123.2 ps left at TT, while local
input setup misses by 117.4 ps. The FF hold margin is only 0.1 ps.
The SS macro clock transition is 119 ps and the TT value is 74 ps.
These results depend on the additional trial routing in all four read lanes.

The [initial stream before pin drawing](measured/adapter1/stream.json) uses the layout after
the hold repair. An independent [GDS read](measured/adapter1/geometry.json)
matches all 358,799 component counts by master and 559,322 via instances
by type, the 649.728 × 1,346.544 µm die and all six macro locations in the DEF.
The internal geometry of ram2p_4096x128 and ram2p_64x127 remains abstract.
The top still needs project approval.

The [synthesis-to-layout proof](measured/adapter1/lec.json) compares 22,921
functions, recognizes 142 replicated clock gates and detects both injected
driver faults. The read-time RTLIL link host has 64 signal ports. The current
Liberty model adds VDD and VSS as inputs. For the RTL-to-synthesis comparison,
[the interface check](repeaters/adapter/link_interface.py) compares bit
names and directions to RTLIL and LEF before making a separate black-box
model for logic. The two unloaded output buses r_last and r_resp remain
declared. The original timing libraries and all physical views are unchanged.

The [RTLIL-to-synthesis proof](measured/adapter1/rtl.json) compares 29,660
functions and resolves 47 clock gates. Both planted changes, a swapped
connection and a different gate, were detected. The [logic interface
record](measured/adapter1/interface.json) covers all 7,569 signal bits.
The rerun checks the RTLIL with digest starting with 6f2e7ec71b0d.
The earlier reading tests used a different RTLIL digest, so they do not
qualify this build. The [top LEF](measured/adapter1/parent_sides.json)
has 6,593 signal pins and 311 VDD and 312 VSS shapes on M8. No separate
pin-side plan was supplied to this inspection.

## Post-merge pin drawing and exact-input regression

Use the [pin-complete stream](measured/adapter1/pin_stream.json) for further physical work. The first GDS merge preserved the cell locations but skipped the standard mdrc.py pins step from flow/all.sh. Its [geometry versus LEF and netlist report](measured/adapter1/before_pin_connect.json) showed incomplete metal on all 6,593 signal pin shapes and 88 ports without metal at their labels. The project writer added drawing metal at 7,216 pin shapes and removed 41,687 duplicate elements in a separate GDS. A second pass made zero changes. The new [KLayout readback](measured/adapter1/pin_geometry.json) preserves all 358,799 component references, 559,322 vias and the six macro placements.

The [GDS connectivity check](measured/adapter1/parent_connect.json) passed on the revised GDS. It checked 29,585 nets and 786,775 pins against the final netlist. Both supplies form one component each. The three macro layout identifiers agree with the actual four lane instances, the link host and the adapter. The check treats the macros hierarchically. Both SRAM types remain abstract. A floating M2 fragment on u_rd.e_d[1252] remains at (314.050, 50.940) µm. The longest individual rectangle is 28 nm, and the two touching rectangles together span 37 by 18 nm. The [DEF comparison](measured/adapter1/fragment.json) found the exact same route in seven trials starting at the clock experiment. The connectivity test counts it separately from opens and shorts.

The [reading regression](measured/adapter1/reading/review.json) compared RTL and RTLIL for this build. The three directed tests passed with 8,949, 29,570 and 12,022 falling-edge comparisons. The sum is 50,541. The test harness reports the longest test (29,570) as its clock field. A separate million random clocks also had no mismatches. Both logic levels were observed on 5,033 of 5,797 bits across both runs. The remaining 764 bits lack that coverage. No gate delays were simulated. The two formal checks link this input to the final netlist.

The [macro power inputs](measured/adapter1/child.json) combine four read lanes at 48.775 mW apiece, a 25.506 mW link host and a 13.117 mW adapter at TT 0.70 V, 1 GHz. This totals 233.723 mW before the top logic. The lane estimate uses switching probabilities. Activity propagation did not converge in 50 passes (STA-2402). Its separate full-memory and idle estimates are 51.776 and 15.641 mW.

The [voltage-drop attempts](measured/adapter1/ir_attempts.json) used 15.84771 mW for the parent logic and 233.723 mW for the macros, or 249.57071 mW estimated at TT. STA-1212 output timing group warnings are present in the standard-cell library. The solver stopped at the memory guard with 4,028 MiB resident before it reported VSS rise. VDD was not evaluated. The 35 mV project budget remains unverified.

The parent remains a trial. Slow-corner setup slack reaches −440.8 ps at 443 failing endpoints, with 2,448 transition violations. Local TT input slack reaches −117.4 ps. Fast-corner internal hold has just 0.1 ps of margin. The connection check alone does not close timing or the full rule deck.
