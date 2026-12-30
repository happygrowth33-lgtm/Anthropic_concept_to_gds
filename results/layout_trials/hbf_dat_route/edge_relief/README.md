# HBF DAT guide trial at 1 GHz

The experiment uses hbf_dat_asap7_1000_cg_v4 on ASAP7 with the original 11 SRAM placements and ports. The [timing comparison](measured/timing.json) uses global-route RC estimates. The [detailed routing history](measured/progress.json) is from the independent original job. Only completed iterations enter that table. Pass numbers are one-based, so iteration 25 in the raw log is pass 26.

## What changed

The original TT run reports 50 transition violations on 46 signals. Another 34 signals are implicated in 34 pass-26 markers. The two sets are disjoint. The grid search changed 46 timing signals and 23 marker signals. Two signals with direct M4 pin access were left alone. The other nine did not meet the improvement tests.

| Observation | Original | Trial |
| --- | ---: | ---: |
| TT pins above 320 ps | 50 | 0 |
| TT maximum transition | 896.8 ps | 316.5 ps |
| TT common setup slack, 200 ps I/O budget | +12.9564 ps | +12.9564 ps |
| TT own setup slack | +62.9564 ps | +62.9564 ps |
| TT hold slack | +35.4508 ps | +35.4508 ps |
| Centre-to-centre guide length on 69 signals | 17,725.314 µm | 10,696.620 µm |
| Layer changes on these signals | 3,367 | 1,029 |
| M6 edge uses in the SRAM window on these signals | 79 | 44 |
| Over-capacity directed grid edges across M2 to M7 | 1,051 | 970 |
| Total excess tracks in this grid model | 1,136 | 1,045 |

The worst TT pin changed from wire30865/A to place24596/A. Its margin is only 3.5 ps. All 146 endpoint access rows are unchanged. A fresh read passed placement checks, produced the same Verilog digest and preserved all 1,105,893 guide records on the other 94,257 guide-bearing nets. The [tree tests](test_guides.py) reject a deleted link, a duplicated link and an off-grid segment on each of the 69 nets.

The reference router can move short locations and involve new nets. See [matching by rule, layer, box and source](measured/locations.csv). In the original pass 26, 31 of 34 violations and 13 of 14 shorts involved an edited signal. In pass 31 the corresponding numbers were 10 of 16 and 2 of 4. Only two markers had identical records on both passes. These intersections describe the selection. The modified database still requires separate detailed routing, extraction, timing, DRC, connectivity, equivalence, power integrity and the full project acceptance checks.

## Search and limitations

The search is deterministic for the supplied inputs. It preserves M1 access, grows a tree on preferred directions on M4 through M7 and avoids new M4 lateral segments in cells touching SRAM interiors. The SRAM window extends from 107.730 to 110.010 µm in X and 171.000 to 230.850 µm in Y. It adds a cost near this edge, especially on M6. Only improvements with no extra guide steps, layer transitions or local M6 demand are retained.

The [ten settings](measured/sweep.csv) use all 80 candidates, including unchanged ones. Marker-first order with via cost 26 and revisits gave the fewest overfull layer edges and the lowest excess. [Per-net results](measured/routes.csv) and the first two sections of [the audit](measured/resources.json) use only the 69 modified signals. The audit replaces their estimated demand in the original OpenDB grid while retaining all other reservations. It checks for negative use, newly overfull edges and increased excess. The original grid counters remain in the trial database. The 969 entries in the original congestion report count a different set of locations. This model cannot predict precise via enclosures, pin access conflicts or final wire lengths.

## Reproduce the saved comparison

From the extracted archive root, use Python 3.11 or later, NumPy, a C++17 compiler, Node.js and Zstandard. The supplied exports support replay without running the router.

~~~sh
sha256sum -c --quiet SHA256SUMS
D=src/hbf_dat_route/edge_relief
export OPENBLAS_NUM_THREADS=1
g++ -std=c++17 -O3 -fPIC -shared "$D/path.cpp" -o path.so
python3 -B "$D/route.py" original replay ./path.so --mode markers --via-cost 26 --revisit
cmp replay/original.tsv physical/original.tsv
cmp replay/trial.tsv physical/trial.tsv
python3 -B "$D/test_guides.py" physical
python3 -B "$D/audit.py" . physical reproduced
cmp reproduced/resources.json "$D/measured/resources.json"
cmp reproduced/routes.csv "$D/measured/routes.csv"
python3 -B "$D/timing.py" reference . reproduced $(cat corners.txt)
cmp reproduced/timing.json "$D/measured/timing.json"
python3 -B "$D/viewer.py" physical view.html
node "$D/test_view.cjs" view.html $(wc -w < corners.txt)
python3 -B "$D/report.py" comparison.csv
zstd -dq layout/5_1_grt.odb.zst -o layout/5_1_grt.odb
sha256sum -c trial.sha
~~~

The timing checker pairs only completed, hash-validated measurements. It checks that the original job, RTL, guide file, constraint scripts, RAM libraries, generated Tcl and warning lists agree. Each run uses the same ASAP7 OpenROAD installation. Reference logs are retained for all corners. The list in corners.txt identifies measured trial corners.

## New runs with the project installation

Use the original v4 checkpoint identified in inputs.sha, its route.guide and its SDC in a read-only /tmp/db mount. Mount this source directory at /tmp/design. Run OpenROAD 26Q4-4490-g51b519df38 with one thread. Run export.tcl with a new empty /work, saving its output as run.log. Generate the two TSV files with route.py as above. Mount the directory with these TSVs at /work and an empty scratch location at /tmp/local. Run patch.tcl once to save trial.odb. In a fresh OpenROAD process set reopen to 1 and source patch.tcl to validate and export the revised guides. The raw guide file in the original job remains untouched.

For timing run src/global_corner/probe.py from the matching project checkout with arguments ROOTFS LAY_HOME hbf_dat_asap7_1000_cg_v4 TT TARGET --guided /path/to/trial.odb. Repeat for SS and FF. Capture stdout and stderr with a checked process exit. The archived log parser expects the memory monitor's successful exit line. The project installation, original job, technology libraries and full RTL are required to rerun OpenROAD.

For the independent routing trial, mount the original 24 binary timing libraries at /tmp/libs, the selected TSVs at /tmp/selection, trial.odb at /tmp/local/trial.odb and an empty writable directory at /work. The default detail.tcl run checks the inputs only. Set RUN_TRIAL_DRT=1 for detailed routing. Inspect the saved routed DB, the marker report and remaining checks separately. This experiment does not change the approved layout count.
