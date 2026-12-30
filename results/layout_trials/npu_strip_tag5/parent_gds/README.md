# Repair of both MAC clocks in the five-bit NPU strip

The two clock nets in the previous strip DEF had a wire object but each ended on M5 at the spine. The wide M6 path had no V5 on either end, and the M4 receiver had no connection. Comparing the original stream with the synthesis netlist identified precisely two open pairs and two isolated M6 conductors. The isolated OpenRCX extraction also omitted both MAC clock pins.

[The generator](../../../../flow/npu_strip_wires.tcl) now uses a 24 nm × 160 nm V5 bar at each end of the 244.128 µm M6 segment, then M5, VIA45 and M4 at the receiving tile. The M6 rule remains 160 nm wide. Both the mirrored upper tile and the normal lower tile use the same construction.

## Checks and limitations

| Measured object | Clock opens | All signal opens / shorts | Logical nets | Signal probes | DRC windows | Markers |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Original strip](measured/original_extracted.json) | 2 | 2 / 0 | 78,988 | 157,130 | — | — |
| [Repaired strip](measured/npu_strip_parent_extracted.json) | 0 | 0 / 0 | 78,988 | 157,130 | 4,840 | 0 |
| [Channel with routed strip](measured/combined_extracted.json) | 0 | 0 / 0 | 83,351 | 163,519 | 5,830 | 0 |

These are two overlapping routing tests. The channel replaces the strip outline with the actual repaired strip assembly. The flash block and all 15 strip children expose LEF terminal metal only. The reports cover the geometry supplied. They cannot qualify the internals, block obstructions, full extracted STA, IR drop, complete hierarchical LVS or final acceptance. Do not use the old trial DEF for routing. In the archive the correct pair is full/npu_strip_tag5_trial.def and full/tag5_wires.odb.

* The [DEF comparison](measured/inputs.json) substitutes only the two clock records. Reversing the two changes restores the original SHA-256. The full OpenROAD rebuild and a fresh read of the resulting ODB both produced the exact reconstructed DEF. Of 78,140 paired nets, 73,989 have routes and 4,151 have coincident terminals. There are also 848 single-output nets and two separately probed unused outputs. The approved HBM and spine LEFs match the previous interfaces on all 10,194 pin shapes.
* The [independent KLayout DEF import](measured/independent.json) checks 15 placements, 1,480 signal vias, eight via masters and zero metal XOR on M4 through M8. It compares every one of the 412,212 V7 array placements before compacting the power records for import. The [geometry comparison](measured/changed.json) detected exactly four added metal paths and six additional via placements, no removals and no edits to the upper channel routing.
* The [channel join](measured/joined.json) matches 12,032 signal pins and 3,053 power rails. There are 9,983 through joins in the flattened synthesis mapping. Signal checks use physical connected components of the GDS, with supply probes also included. The 625 M8 and lower power components in the combined view are expected before M9. The separate power check compares the proven upper network, including every reference, 397,008 V8 arrays, 33,744,120 cuts and 216 M9 straps. Together the checks give one component for each supply.
* The project engine ran all 266 ASAP7 rules with no regions skipped. See the [strip](measured/parent.json) and [channel](measured/combined.json) reports and the per-window CSVs in measured. Each cache item is bound to the rule source, binary, geometry, window coordinates and digest of the result. Restarting the strip at window 4,838 and rerunning the last windows gave the same marker database after decompression. Only elapsed time, CPU time and memory are excluded from the report comparison.
* [OpenRCX](measured/summary.json) on the **two-clock fixture only** found the spine and tile in each resistance chain. Series resistance is 2,924.4279 Ω per clock. Wire capacitance is 23.3268 fF for tile 0 and 23.3264 fF for tile 1. Pin capacitance and coupling to the other strip nets are outside that measurement. No pre-repair end-to-end delay is defined.

## Reproduce from NPU-strip-clock-trial.zip

Verify the bundle from its root. The work directory contains the DEF fixtures, selected and prior LEFs, the two parent streams, Yosys JSON for each top, upper power proof and the corrected OpenROAD checkpoint. The original defective stream is generated only as a negative test. Python 3.11+, KLayout 0.30.14 and Node are used below. Run in a fresh extracted copy.

~~~sh
sha256sum -c --quiet SHA256SUMS
export PYTHONPATH="$PWD/source:$PWD/engine"
export PYTHONDONTWRITEBYTECODE=1
D=source
W=work
P=platforms/asap7
T=$P/lef/asap7_tech_1x_201209.lef
python3 -B "$D/inputs.py" "$W"
cmp "$W/full/npu_strip_tag5_trial.def" "$W/build/npu_strip.def"
python3 -B "$D/viewer.py" "$W" "$T" "$D/measured/summary.json" check.html
node "$D/test_view.cjs" check.html
cmp check.html NPU-strip-clock-KO.html
python3 -B "$D/build.py" "$W" "$T" original
python3 -B "$D/build.py" "$W" "$T" corrected
python3 -B "$D/independent.py" "$W" "$P"
python3 -B "$D/join_channel.py" "$W"
~~~

Use the matching ORFS root with /OpenROAD-flow-scripts/flow/platforms/asap7 for the rule deck and OpenROAD. The original run used OpenROAD 26Q4-4490-g51b519df38 and Yosys 0.68. Copy the included engine sources into a writable directory if necessary. Run the commands below inside the ORFS environment with the same working directory and variables. Use its Python with klayout.db available. New caches must be created when a digest changes.

~~~sh
g++ -O2 -shared -fPIC -static-libstdc++ -static-libgcc -o engine/libmdrc.so engine/mdrc.cpp
python3 -B "$D/extract.py" "$W" original
python3 -B "$D/extract.py" "$W" npu_strip_parent
python3 -B "$D/hierarchy.py" "$W"
python3 -B "$D/differences.py" "$W"
unset MACROS
python3 -B "$D/resumable.py" "$W/build/npu_strip_parent.gds" "$W/check/parent.json" "$W/check/parent"
python3 -B "$D/resumable.py" "$W/build/npu_channel_with_strip.gds" "$W/check/combined.json" "$W/check/combined"
mkdir "$W/check/replay"
cp "$W/check/parent/inputs.json" "$W/check/replay/"
find "$W/check/parent" -name '*.gz' ! -name 004839.gz ! -name 004840.gz -exec ln -t "$W/check/replay" {} +
python3 -B "$D/resumable.py" "$W/build/npu_strip_parent.gds" "$W/check/replay.json" "$W/check/replay"
python3 -B "$D/report.py" "$W" rebuilt-reports
~~~

For the full rebuild, mount project at /proj, job at /work, tests at /tmp/tests, and a new writable directory at /tmp/trial. Set TRIAL_DIR=/tmp/trial, BLOCK=npu_strip and DESIGN_NAME=npu_strip. Run OpenROAD with -no_init -exit -no_splash -threads 1 on /tmp/tests/repair-main.tcl, then on /tmp/tests/reopen.tcl in a clean session. Compare both exported DEF files with the archived corrected DEF. The prior clock generator is confined to tests/before.tcl for the negative control.

To rebuild the clocks only, run fixture.py on the original DEF and place the resulting clocks.def next to the LEFs in /tmp/input. Run clocks.tcl with the original or current generator bound at /proj/flow/npu_strip_wires.tcl and a separate writable /tmp/trial for each run. Bind the resulting clocks.odb at /tmp/input.odb before running clock_rc.tcl. The old and new fixtures, SPEF and logs are retained for comparison.
