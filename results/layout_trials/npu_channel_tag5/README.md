# NPU channel routing trial with the updated strip

The lower abstract comes from the strip with two 5-bit MAC interfaces. The flash end uses its 9.984 µm internal gap trial. The channel outline remains 649.728 × 7945.392 µm. The updated strip is 6596.160 µm high and the flash end begins at 6598.848 µm. The seam is 2.688 µm high. The updated strip moves 6,543 of its 12,032 signal pins. All 6,593 flash signal pins match the reference. The parent netlist is from npu_channel_asap7_1000_cg_probe.

## Parent GDS

The [parent routing trial](parent_gds/README.md) includes the selected ten signal changes, the power grid and child pin metal. The check covered all 5,830 parent windows with zero markers. Child interiors and final acceptance remain open.

## Routed flash interface

The [latest channel trial](flash_interface/README.md) replaces the upper abstract with the routed adapter LEF and re-extracts all 2,230 paths. Moving the M6 tracks of ten bridges reduced their mean wire resistance by 2.97% and capacitance by 2.36%. Both new variants passed the signal seam check. Full parent timing and the final strip remain open.

## Routing and checks

The baseline connected 2,230 internal pairs but left 546 V6.S.1-2-3 spacing markers. A one-pitch shift separated the centers of two 32 nm cuts by 64 nm, leaving 32 nm between edges. The project deck requires 45 nm. The plan keeps every endpoint fixed and replaces these 546 jogs with two separate M6 segments linked vertically on M5. The two V6 cuts are at least 128 nm apart vertically. The revised layout uses 17 M6 tracks. It adds 1,092 V5 cuts and 14.656 µm of centerline wiring. Timing and parasitic impact await extraction.

The saved DEF retains 177 straight M5 paths, 355 straight M7 paths, 1,152 M7–M6–M7 jogs and 546 M7–M6–M5–M6–M7 paths. External ports coincide with 11,828 child pins. The 288 unused high dm bits and 2,049 unconnected downlink outputs are accounted for separately.

The diagnostic GDS contains the signal seam and its terminal metal only. KLayout read it back and checked layer islands. The project ASAP7 deck evaluated 266 rules over eight windows and returned zero markers. The full powered DEF was written again from a fresh OpenROAD process and matched byte for byte. Rechecking all signal routes and pin positions on that DEF reproduces the signal-only results.

The M8 power ports come from the standard strip 3_place and flash 4_cts snapshots. Signal coordinates agree exactly with the earlier export. The standard channel PDN script placed 216 M9 straps. Every same-supply crossing on 3,676 M8 rails has one via array. The DEF contains 198,396 VDD arrays and 198,612 VSS arrays. No missing, duplicate or opposite-supply array was found. The rail graph contains one component per supply at this interface.

The scope excludes child interiors, final child obstructions, full-chip DRC, IR drop, electromigration, extracted timing and final acceptance. Confirm all interfaces with the final child views before integration. The 5-bit MAC still needs a physical implementation.

## Reproduction

1. Mount the project snapshot at /proj, the original channel run at /work, and a writable scratch folder at /tmp/channel. Use the project OpenROAD and its ASAP7 platform. Export the two child signal views with the adjacent strip export_pins.tcl. Name them npu_strip.txt and npu_flash_end.txt. From the repository root run `python3 channel_refs.py <folder> <folder>`.
2. Run channel.tcl without CHANNEL_PDN. Make a fix subdirectory. Run `python3 plan.py <folder> <folder>/fix/plan.txt` on the original routed DEF, then run repair.tcl and reopen.tcl in separate OpenROAD processes. Compare the two saved DEF files. The checked plan is also in repaired/plan.txt.
3. Copy both exported text files and pairs.tsv next to each DEF. Run `python3 verify_channel.py <directory>` for each. Run seam.py with the same directory under the project KLayout Python, then invoke `python3 flow/drc_asap7.py <directory>/signal_seam.gds <directory>/seam_drc.json 1` for each diagnostic. The baseline is a negative check.
4. For the PDN variant, use export_pdn.tcl on both databases with INPUT_ODB set. Save the results in a power subdirectory. Run `python3 power_refs.py <folder>`. Mount power at /tmp/channel, create fix under it and reuse the checked plan. Run channel.tcl with CHANNEL_PDN=1 and repeat repair.tcl, reopen.tcl and the DEF checks. Finally run `python3 verify_power.py <folder>/power` to check the strap and array geometry against the two sets of child rails.
