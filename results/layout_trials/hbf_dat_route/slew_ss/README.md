# Four more HBF DAT guide changes

The first route changed 69 nets, preserving the original standard cells, SRAM positions and ports. It removed every TT and FF transition violation. At SS, six pin failures remained on four additional nets. The second trial preserves those first 69 guide lists verbatim and replaces the four additional lists. The underlying clock target remains 1 GHz.

| Additional signal | Affected SS pins | Original guide length | New guide length | Original layer changes | New layer changes |
| --- | ---: | ---: | ---: | ---: | ---: |
| _006818_ | 1 | 104.88 µm | 73.53 µm | 24 | 24 |
| _006833_ | 3 | 106.59 µm | 72.96 µm | 22 | 20 |
| net15243 | 1 | 201.21 µm | 99.75 µm | 38 | 12 |
| net29261 | 1 | 274.74 µm | 161.88 µm | 92 | 26 |
| Total | 6 | 687.42 µm | 408.12 µm | 176 | 82 |

The figures use global grid centres. The actual detailed route can differ. Four cost settings produced four legal grid trees each. The selected via cost of 11 minimized the total edge count after requiring all four routes. Shortening the guides by 40.6% does not imply a proportional improvement in delay.

## Electrical and physical checks

The [matched estimates](measured/timing.json) compare each measured corner to the original guided database. The [Korean comparison](measured/HBF-DAT-73-KO.csv) also includes the [69-net experiment](../measured/edge_history/README.md). SS violations above 320 ps fell from 56 to 6 to 0. The limiting pin changed from wire15245/A in the first trial to _095769_/B at 317.6 ps in the second. The 2.4 ps margin at SS needs confirmation on the extracted layout.

| Corner | Transition violations | Worst transition | Margin | Common setup | Hold |
| --- | ---: | ---: | ---: | ---: | ---: |
| TT | 50 → 0 | 309.7 ps | +10.3 ps | +12.96 ps | +35.45 ps |
| SS | 56 → 0 | 317.6 ps | +2.4 ps | -254.38 ps | +63.21 ps |
| FF | 49 → 0 | 309.4 ps | +10.6 ps | +105.38 ps | +19.20 ps |

The [reopened trial](measured/resources.json) has the same Verilog and all 156 original access records. Exactly 73 exported guide sets differ. The other 94,253 sets match. Estimated overfull edges fell from 1,051 to 969 with no local increase in excess demand. Reopening the actual ODB and running check_placement also succeeded. These results cannot establish a marker count for the new detailed route.

The [critical SS path](measured/setup.json) begins at u_wr.dr_a[1] and ends at raddr[1] of bank 1, column 3. Its data arrives at 2,023.5 ps against 1,769.1 ps required. Of the 1,141.5 ps launch-to-arrival interval, 536.1 ps lies in the reported increments for twelve hold buffers, including wire delay. The [23 pin rows](measured/HBF-DAT-SS-path-KO.csv) show branching along the path. Changing those cells requires checking other endpoint holds first. The −254.38 ps worst SS setup, global congestion and pending final route checks keep this trial outside the accepted set.

The [detailed-router input check](measured/preflight.log) reopened all 1,581 planned records on 73 nets using the 24 timing libraries. The added paths passed the selection checks for a detailed routing trial. The v4 router is allowed to finish before the next candidate starts.

## Replay the guide search and reports

Run the following from the extracted HBF-DAT-73-trial.zip root with Python 3.11+, NumPy, g++ and Node. This repopulates a scratch folder. The original 69-net data and the 73-net comparison have independent manifests and logs.

~~~sh
set -eu
sha256sum -c --quiet SHA256SUMS
D=src/hbf_dat_route/slew_ss
E=src/hbf_dat_route/edge_relief
H=src/hbf_dat_route/measured/edge_history
export OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
mkdir replay
cp -r "$D/measured/original" replay/
g++ -O3 -std=c++17 -shared -fPIC "$E/path.cpp" -o replay/path.so
python3 -B "$D/plan.py" previous replay replay/path.so
cmp "$D/measured/physical/trial.tsv" replay/physical/trial.tsv
cmp "$D/measured/physical/original.tsv" replay/physical/original.tsv
cp saved/*.v saved/*.guide "$D/measured/physical/"*.log replay/physical/
sha256sum saved/trial.odb >replay/trial.sha
python3 -B "$D/check.py" previous replay
cmp "$D/measured/resources.json" replay/resources.json
python3 -B "$E/timing.py" "$H/ref" "$D/measured" replay $(ls "$D/measured/check")
python3 -B "$D/path_check.py" "$D/measured/check/SS/probe.log" replay
cmp "$D/measured/setup.json" replay/setup.json
python3 -B "$D/view.py" "$D/measured" replay/guide.html
cmp replay/guide.html HBF-DAT-73-KO.html
node "$D/test_view.cjs" replay/guide.html "$(ls "$D/measured/check" | wc -l)"
~~~

The physical step uses the same original OpenROAD database, patch.tcl and isolated reopen procedure as [the first trial](../edge_relief/README.md). Use the new original.tsv and trial.tsv together from measured/physical. Never apply the 73 changes on top of the previously edited ODB. The package contains the new guided ODB and both full guide exports. The project source tree, ORFS installation and its timing libraries are external requirements for a fresh STA run.
