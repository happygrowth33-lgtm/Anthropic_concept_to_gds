# NPU edge B rechecked routing totals

The 31-net capacity-aware trial reached 95 total markers in pass 14, down from 16,406 in pass 1. Of those 95, the table assigns 44 to M2. Across all layers it assigns 25 to the short family, 25 to metal spacing, 33 to end-of-line keepout, 8 to other end-of-line checks and 4 to via spacing. The layer and rule breakdowns overlap.

[Progress by pass](measured/NPU-edge-B-KO.csv) uses only counts after the final check of each pass. Pass 15 was still running when the first 14 were frozen. The most recent saved marker report, pass 11, contained 212 markers. It cannot provide the coordinates of the remaining 95 in pass 14.

Of the 212, only 13 match the same rule, layer, box and source set in the pass 6 report. Nine of these concern metal spacing and four concern shorts. In the pass 11 records, 31 name VDD or VSS. None explicitly name the 31 revised guide nets. That observation alone does not show which change will resolve the remaining violations.

Use [the marker list](measured/markers.csv) for both sets of locations and [the parsed log](measured/summary.json) for the distinction between router totals and stored locations. The CSV flags a supply when VDD or VSS is named by the marker. It does not classify the root cause. The raw log and two report files are gzip compressed.

To refresh, run python3 -B markers.py DRT_DIRECTORY from this folder. The directory must contain detail.log and the work/reports/asap7/npu_edge_b/base tree. The original input, output and matched geometry remain separate from approval records.

## Passes 15 through 42

[The later snapshot](pass42/shorts.json) includes every completed count through pass 42 and eight saved coordinate reports at passes 6, 11, 16, 21, 26, 31, 36 and 41. The router log numbers iterations from zero. Reports indexed 35 and 40 contain the coordinates for passes 36 and 41. The counts were four for passes 36 through 42. The four locations in pass 41 were all M2 shorts in a 640 × 1,800 nm rectangle. One pair, net22115 and net23944, matched a short in pass 36 in type, layer, location and nets.

[pin_window.tcl](pin_window.tcl) reopens the exact global routing input to obtain terminal centers and the placement. The eight incident signals are distinct from the 31 signals with changed routing guides. The distance from the repeated short to the nearest net22115 pin is 45 nm. For net23944 this distance is 2,884 nm. Inspect net23944 first once the detailed route database is available. No wire shape or route success is inferred from the guides.

Run trace_shorts.py with the detailed routing directory, pin window outputs and an empty destination. The pin window input is verified against drt/inputs.json. Use the latest saved report for coordinates and the later log for counts.
