# Global routing estimates at a 1 ns period

The [timing table](measured/timing.csv) contains only completed, verified OpenROAD reports. Each row uses the parasitics estimated from a global routing database. These measurements do not establish detailed routing, extracted timing, equivalence, DRC or project acceptance.

- The own setup column retains each block's interface delays. The common setup column uses the project rule of 200 ps per interface pin, combined with internal setup. Hold uses the original constraints.
- The virtual I/O clock tracks the midpoint of the minimum and maximum clock latency at each corner. Compare a variant to the original at the same corner.
- The original, short, capacity and fullchain names distinguish copies of the same block. The database, netlist, constraints, libraries and script are checked against the run manifest. Each variant changes only global guides. Logs and inputs are in the corresponding block and variant directory.

## Edge B

The original TT check has 35 transition violations on 31 nets. Routing each of those directly reduced the transition count to zero but added 1,872 overfull M6/M7 grid edges. That first short trial is unsuitable. The capacity trial reduced the estimated length from 10.20927 to 6.31959 mm, preserving 69 terminal guides. Its 654 guide records match after the database is reopened. The common setup margin increased from +27.1 to +73.8 ps at TT and from +94.4 to +253.7 ps at FF. Own setup still fails both checks.

## Edge A

There are 150 original TT nets with transition failures. The capacity trial examined 140 signal nets, changed 31 and retained 109. External, clock and unmatched terminal cases were left alone. At TT the transition count dropped from 160 to 127, with no change to worst setup. At FF it dropped from 110 to 83.

The path from f_d[1106] to the SRAM write data pin passes through exactly 24 BUFx2 cells at both corners. For these cells the sum of output-to-sink Manhattan distances is 768.801 µm. The initial guides span 1,712.850 µm. The M5–M7 search did not shorten any of these 24 connections by at least 10%. The M2–M7 search shortened seven, leaving the buffer cells, input port and last SRAM guide untouched. The combined length is 1,446.090 µm. All 498 records matched after reopening, including 48 original terminal records. At TT the new worst input is f_d[1120]. Worst common setup changed from −718.99 to −668.84 ps. At FF the worst input changes to f_d[888] and common setup improves from −336.66 to −298.97 ps. Hold remains at +5.33 ps at TT and −46.54 ps at FF. The latter requires a separate repair.

## Capacity and validation

Capacity and usage are recorded in hundredths of a track per preferred grid edge. Reserve a whole track for each new crossing. A net may reuse its original budget. Existing overuse can remain. Via capacity, pin access and detailed spacing remain open. Length is a global cell centerline measure with 570 nm pitch. The final row on edge A has an additional 318 nm of height. The comparison normalizes this row for length only and preserves its actual bounds on write.

The following commands reproduce the planning comparisons from the saved data, using Python 3.11, NumPy and a C++17 compiler. Run from this directory. Use a new temporary directory for generated files.

~~~bash
work=$(mktemp -d)
for block in npu_edge_a npu_edge_b
do
    cp -r "measured/$block" "$work/$block"
    for f in "$work/$block"/grid/M*.bin.gz
    do
        gzip -dc "$f" > "$work/$block/$(basename "$f" .gz)"
    done
    cp "$work/$block/grid/grid.log" "$work/$block/grid.log"
    python3 edge_capacity.py "$work/$block" "$work/$block/replay"
    cmp "$work/$block/replay/trial.tsv" "measured/$block/capacity/trial.tsv"
done
dir="$work/npu_edge_a"
for f in "$dir"/holds/M*.bin.gz
do
    gzip -dc "$f" > "$dir/holds/$(basename "$f" .gz)"
done
python3 hold_chain.py "$dir" "$dir/replay_chain"
python3 hold_chain.py "$dir" "$dir/replay_full" --all-layers
cmp "$dir/replay_full/trial.tsv" measured/npu_edge_a/fullchain/trial.tsv
~~~

To measure a saved database again, run probe.py from the project root with the ORFS root filesystem, layout job directory, original job name, corner and output directory. Use --guided with a copy made by edge_apply.tcl for B or apply_a.tcl for A. Apply apply_chain.tcl only to the A capacity copy. Each script reads EDGE_DB and the trial.tsv in EDGE_DEST, then writes a new short.odb in EDGE_DEST. The collector checks the reopened guides, terminal identities, measured values and input digests. The saved tables omit unfinished corners.

For the edge B detailed routing input check, point EDGE_TRIAL at the capacity folder and source check_drt.tcl after loading the candidate ODB. The [input test](measured/npu_edge_b/capacity/drt_load.log) verifies the database contains exactly the expected 654 records on the 31 selected nets. Repeat the check through the PRE_DETAIL_ROUTE_TCL hook before invoking the router. This test checks the input database only.
