# SRAM capture timing and shorter signal routes

These runs use the hbf_dat V4 pre-fill design. The project gate remains unchanged. The timing, routing and clock tests have separate inputs.

## Short2

The second route for net30864 is the only change relative to the repaired reference. The original and reloaded DEF hashes are in ../setup/measured/short-readback.json. The DEF is distributed as HBF-DAT-V4-Short2-Prefill.def.gz. To compare the parasitics, use extracted.py with the two raw OpenRCX SPEF files and a new output path. This checks the net identity, units and two terminal records. It sums the RES entries and reports the D_NET total excluding pin capacitance.

The check uses the same project timing libraries and pin constraints as the original run. The log in timing/short-tt.log records the sense pin directly even when it no longer appears in the violations report. At TT, wire30865/A changed from 1,100.3 to 156.83 ps. The limit is 320 ps. One violation cleared and none appeared. Internal hold changed from −2.8 to −2.9 ps. The TT result applies only to Short2.

## Twelve more routes

The 12 two-terminal signals were selected from the TT slew report by location. cluster.py reads the original routes and obstacles and uses the existing track search. extend.py retains local M1 through M3 access on three signals. Each replacement is added to the obstacles before considering another signal. The 12 signals all start from the same Short2 database. The order and route deltas are in plan.json and ops.tsv in the per-trial directory of the verification archive.

To apply a trial, mount the Short2 database at /tmp/original/5_2_route.odb and run the trial's edit.tcl with its ops.tsv in /work. In a fresh process mount the saved database at /tmp/test.odb and run verify.tcl in an empty work directory. readback.py compares the entire exported DEF outside the changed wire bodies, the terminal declarations, the Verilog bytes, the routed segments, their vias and exact terminal trees. Its arguments are the Short2 DEF, reference Verilog, plan directory, reloaded design directory and destination JSON. Place the reloaded changed.odb there as well.

The three OpenROAD checks use a 2 µm overlap. Each check reads the same trial database in a new process. corridor.py merges equal report entries in the overlap and checks the windows against the bounding rectangle of the new centerlines. Existing wires beyond the region, final fill, cross-corner timing and full GDS checks are outside this local result. The avoid.py script uses reported metal ends and cut conflicts to propose alternative tracks, keeping the neighboring routes as obstacles. Every round needs a new readback and new DRC.

## SRAM clock experiment

The address experiment retains Hold1 and changes seven more address cells. In the clock trial only clkbuf_leaf_2_clk was changed relative to that experiment. See leaf.tcl, observe.tcl and compare_clock.py. Use the trial root, reference DEF, timing log directory and destination JSON as arguments. Pin counts are distinct reported internal hold endpoints. Both FF and TT results degraded, so the change is excluded from all routed deliverables.

## Results for the 12 channel nets

All four checkpoints use the same 12 names, the same Short2 parent, the same unchanged DEF bytes and the same original Verilog. The old combined length was 4,195.648 µm with 1,610 vias. The per-window counts below are from fresh OpenROAD checks of the saved databases. Total counts include repeated markers from overlapping windows only once.

| Trial | Routes changed from prior plan | Length (µm) | Vias | Lower | Center | Upper | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ch12 | 12 | 1,821.742 | 300 | 5 | 15 | 12 | 32 |
| ch12b | 10 | 1,819.908 | 324 | 1 | 5 | 3 | 9 |
| ch12c | 6 | 1,820.164 | 324 | 0 | 1 | 0 | 1 |
| ch12d | 1 | 1,819.908 | 324 | 0 | 0 | 0 | 0 |

The last pass only changed net27367 near the M6 corner with net30355. The measured total length and via count happen to match the second plan exactly. The actual DEF digests and routes differ. [Trial comparison](measured/ch12-comparison.json), [DEF readback](measured/ch12d-geometry.json) and [DRC windows](measured/ch12d-drc.json) define the scope. Channel12 is a pre-fill experiment. It has neither Hold1 nor the 7 address changes nor the larger clock buffer. Further full-chip checks are required.

The [saved pre-fill DEF](HBF-DAT-V4-Channel12-Prefill.def.xz) corresponds to ch12d. Its uncompressed SHA-256 is the `trial_def` value in the readback report. [OpenRCX](measured/ch12d-rcx.log) finished extracting 94,823 nets before jobs stopped at 22:57 UTC on 30 December 2026. TT timing was interrupted. The earlier Short2 timing results apply only to that parent.
