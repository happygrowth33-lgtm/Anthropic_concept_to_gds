# NPU channel parent stream

This is an unapproved layout trial of the selected ten-path repair. The GDS top is **npu_channel_parent_trial**, 649.728 × 7,945.392 µm on a 0.25 nm grid. The two subcells ending in _pins contain terminal metal from the routed flash LEF and the 5-bit strip trial LEF. Neither child contains internal routing or devices. This trial leaves the two attention result ports and the accepted head unchanged.

## What was checked

| Check | Observed result |
| --- | --- |
| [Stream readback](measured/readback.json) | 11,828 external ports and matching labels, 22,301 child terminal shapes including supply rails. Zero XOR area on M4, M5, V5, M6, V6 and M7 relative to the selected seam plus terminal metal. |
| [Signal extraction](measured/signals.json) | 14,346 signal nets from Yosys. All 30,453 terminal probes match including 2,049 unconnected child outputs. Zero opens, shorts, unsupported cuts, missing or orphan metal. |
| [Boundary access](measured/access.json) | All 4,460 internal contacts stay within the intended child pin. M5 has 354 overlaps extending 54 nm into the pin, M7 has 4,106 extending 58 nm. No signal via cut enters either child footprint. |
| [Power topology](measured/power.json) | 3,676 M8 rails and 216 M9 straps. One component per supply, zero cross-supply, missing or duplicate connections. All 397,008 sites match the DEF. |
| [Parent rules](measured/coverage.json) | All 5,830 cores used the 266 project rules. Zero markers and zero cores with upper-layer shortcuts. Transistor-dependent checks have no devices in this abstract stream. |
| [Fault controls](measured/signal_controls.json) | Removing a V6 produces one open. Adding an M4 bridge produces one short. A missing column of 312 arrays and a 1 nm off-pin shift were each detected. The original GDS remained unchanged. |

The parent has 11,828 external nets, 2,230 internal pairs and 288 single-output nets. Probes also include the child outputs that Yosys omitted from the netlist. Power is checked independently on M8 and M9. There is no V7 cut in the stream. The supply graph uses the actual rail and strap footprints. It verifies every V8 instance and the shapes in each repeated master.

Five GDS array references encode 198,396 VDD and 198,612 VSS locations. The standard master has 85 cuts. The 312 VSS landings at the flash edge use 80 cuts and a measured metal width of 1,529 nm for the nominal 1,530 nm template. The combined count is 33,744,120 cuts. The DEF grid is 1 nm. Readback verifies the converted geometry at 0.25 nm resolution.

## Checkpoint audit

The memory guard stopped the first three processes after 3,960, 4,600 and 5,470 saved cores. The four segments cover 1–3,960, 3,939–4,600, 4,579–5,470 and 5,449–5,830. Every restart used the same GDS and deck with a 2 µm halo and repeated 22 cores. All 66 duplicates match including rule counts, marker counts and metal areas. The retained [per-core table](measured/coverage.csv.gz) contains each core once. Its nine sums equal the independently merged M1–M9 areas from KLayout. The ordinary deck's final report was interrupted. The coverage file is a separate audit of the project rule function on the entire parent abstract.

## Replay from the inspection archive

Use Python 3.11+, KLayout Python 0.30.14, a C++17 compiler and Node.js. The archive includes the synthesized Verilog and its Yosys 0.68 JSON export. Verify the recorded evidence before repeating the geometry run. The quick commands use only the Python standard library and Node.

~~~sh
sha256sum -c --quiet SHA256SUMS
python3 source/parent_gds/join_checks.py run windows tail1 tail2 tail3
mkdir -p geo
cp run/templates.def geo/npu_channel_trial.def
cp layout/fix/npu_strip.txt layout/fix/npu_flash_end.txt layout/pairs.tsv geo/
python3 source/parent_gds/access.py geo choices.csv.gz run
python3 source/parent_gds/viewer.py geo choices.csv.gz run review.html
node source/parent_gds/test_view.cjs review.html
~~~

For a new run, create an empty folder and point ORFS_FLOW at the included platform directory. The engine library must be built in its source directory. Use absolute input paths for the DEF reader because KLayout resolves relative LEF paths from the DEF directory. Keep Python assertions enabled. Use only a disposable folder for fault injection.

~~~sh
export ORFS_FLOW="$PWD/platform"
export PYTHONPATH="$PWD/engine:$PWD/source/parent_gds"
unset MACROS MDRC
g++ -std=c++17 -O2 -shared -fPIC -static-libstdc++ -static-libgcc -o engine/libmdrc.so engine/mdrc.cpp
py=source/parent_gds
mkdir fresh
cp run/synth.json fresh/
python3 "$py/arrays.py" layout/npu_channel_trial.def fresh
python3 "$py/stream.py" "$ORFS_FLOW/platforms/asap7" "$PWD/layout" "$PWD/fresh"
cmp fresh/npu_channel_parent.gds run/npu_channel_parent.gds
python3 "$py/readback.py" fresh layout
python3 "$py/power.py" fresh layout/npu_channel_trial.def
python3 "$py/signals.py" fresh layout
python3 "$py/faults.py" write fresh
python3 "$py/faults.py" signals fresh layout
python3 "$py/faults.py" power fresh layout/npu_channel_trial.def
python3 "$py/check_deck.py" fresh
~~~

Use the parent file for interface review only. Merge the final child layouts and repeat DRC, connectivity, extracted timing, IR drop and current-density checks before considering acceptance. The routed flash abstract itself remains a trial. The electrical values in the viewer describe the selected seam RC and do not predict block frequency.
