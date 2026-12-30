# Two-port attention tile routing

The reference is attn_tile_asap7_1000_BANK_LG6_cg_probe. It has 34 instances, including 16 **outline-only** groups. The original, accepted head has layout ID 48f1fae92dadb598. The other macro IDs and all pin positions are unchanged. The trial is for integration and is outside the acceptance count.

## Local repair

The upper and lower M5 pins of 1,264 connections differ by one 48 nm track. Two 24 nm V5 cuts joining these pins on one M6 row leave only 24 nm of clearance. The minimum is 33 nm. The old single-row connection caused every V5 spacing marker on the reference. The other four wire markers in its full rule check were on M4.

The tile drawer now uses two horizontal M6 segments, separated by 128 nm, joined vertically on M7. It avoids the existing M7 signals and power straps. It uses at most four M6 rows per gap. The three gaps have 316, 632 and 316 changes. The new geometry adds 2,528 V6 cuts and 252.288 µm of centerline across the tile. The full DEF diff changes only these 1,264 of 39,658 signal nets. VDD and VSS both form one piece, and the merged trial GDS has no connectivity faults.

The independent KLayout spacing check sees 1,264 V5 markers before and zero afterwards in the three gaps. All V6 spacing counts are zero. The unchanged cuts in these gaps have matching hashes. This result only establishes cut spacing at the interfaces. It does not cover all the other rules, the full die, or the internal layout of future groups.

An independent run of the project deck covered three full-width 5.728 µm bands in 189 windows. All 266 rules were loaded. Wire counts changed from 316, 632 and 316 to zero in all three bands. Neither run has supply markers. The 4,631 markers inside cells match by rule and by band. This check excludes latch-up and the remainder of the tile. See [the baseline](measured/band_original.json) and [the repair](measured/band_repaired.json).

## Full tile rule check

The short 128 nm version was checked with the project deck across all 2,646 windows. The deck has 266 rules and the standard macro handling limits 136 windows to upper metals. The [full comparison](measured/full_delta.json) uses the rule, origin, geometry and multiplicity of each marker. It verifies the GDS digest before comparing the reports.

| Marker origin | Reference | Short M7 detour | New |
|---|---:|---:|---:|
| V5.S.1-2-3 on wires | 1,264 | 0 | 0 |
| M4.S.5 on wires | 4 | 4 | 0 |
| Supply grid | 0 | 0 | 0 |
| Cell interiors | 20,542 | 20,542 | 0 |

All 20,546 remaining markers match the reference. The four remaining wire edges also match the standalone accepted head at its tile placement offset (1,595.808, 1,008.720) µm. The head layout ID is 48f1fae92dadb598. This check covers the merged stream with 16 outline-only group instances. The design still requires replacement groups, timing, supply analysis and physical rechecks. The second, 832 nm span is outside this comparison.

## Parasitic comparison

The table covers precisely the changed paths. Resistance runs between terminal nodes, excluding dangling branches. Capacitance is the SPEF net total excluding pin loading. These are OpenRCX extractions with the ASAP7 corner-0 rules.

| Route | Mean R (Ω) | Mean C (fF) |
| --- | ---: | ---: |
| Original | 59.878 | 0.19244 |
| 128 nm on M7 | 78.980 | 0.22019 |
| 832 nm on M7 | 74.415 | 0.27288 |

The short span limits added capacitance. The long span reduces resistance relative to the short span and has only been checked in the database and extraction. Timing remains open. The trial LEF and TT Liberty output from OpenROAD match the reference byte for byte. OpenSTA returned no constrained paths through the 1,264 selected nets in either case. Both trials have 4,671 drivers without parasitics and no partially annotated drivers. The 3,099 coincident external ports and 1,572 spare pins have no drawn wire. Recheck timing, full DRC, power and the macro identities after replacing the group outlines.

## Reproduction

1. Mount the reference run at /work, sources at /proj and an empty directory at /tmp/tile. Use one fresh OpenROAD process per Tcl script. Run inspect.tcl, then run Python on plan.py with the scratch directory and the span in nm. Use 128 for the short span.
2. Run repair.tcl and reopen.tcl, then verify.py on that directory. For a separate reconstruction put the updated flow/attn_tile_wires.tcl in /tmp/tile and run native.tcl. It redraws all 34,987 wired nets. Compare native.def, repair.def and reopened.def. The measured hashes are in measured/verified_defs.sha256.
3. Run extract_original.tcl and extract_repaired.tcl, then compare_rc.py with the same directory. For models.tcl mount each version as the final ODB, SDC and SPEF under /work/results/asap7/attn_tile/base. Mount this test folder at /tmp/trial and the original child runs at /macros by block name. Supply the space-separated block names in MACROS.
4. Merge the new DEF using the same child GDS files through ORFS. Run the project pin extraction and connectivity check. Run cuts.py with the GDS path, scratch directory, and either original or repaired. For the wider band check, use seam_drc.py with the GDS path and output JSON, the project flow on PYTHONPATH and the same MACROS.
\n5. Run flow/drc_asap7.py on the short-span merged GDS with the same child macro list as the parent. Place full_drc.json, full_drc.lyrdb.gz and the full.sha256 record under measured/. Run full_compare.py with the original check directory, the new merged GDS and the new DEF. The head comparison uses the measured/head_edge.json coordinate record.\n