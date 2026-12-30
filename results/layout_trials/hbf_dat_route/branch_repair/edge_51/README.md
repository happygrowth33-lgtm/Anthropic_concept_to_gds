# HBF_DAT at the SRAM boundary

This experiment targets the coordinates in the 51st v4 pass, saved as 5_route_drc.rpt-50.rpt. The original job and the 93-buffer trial are both preserved.

All nine v4 markers lie within 1 µm of the left edge of the bank 1, column 0 data SRAM. There are three M2 spacing markers and six M6 shorts. None has both the same source list and the same coordinates as pass 46. Five markers have a signal whose guide list differs in the 93-buffer trial. Four of the six M6 boxes lie outside the same-layer guides of both nets, including one net with no M6 guide. A guide is a routing preference and can differ from the final wire path.

## A separate two-net alternative

Only two short locations actually intersect an M6 guide of the 93-buffer design. These identify net20906 and net23877. The new trial keeps the four original terminal accesses. A two-grid-cell exclusion was added around the six M6 boxes during path search. Supply, reset and clock nets are untouched. The rule markers belong to the original route. This test gives no credit for clearance on a new detailed route.

| Measurement | 93-buffer parent | Two rerouted nets |
|---|---:|---:|
| Modeled grid edges over capacity | 969 | 955 |
| Modeled excess demand | 1,043 | 1,028 |
| Grid edges in both changed trees | 379 | 377 |
| Layer transitions in both trees | 42 | 50 |
| Minimum same-layer gap from net20906 to its reference box | 0 | 23.424 µm |
| Minimum same-layer gap from net23877 to its reference box | 0 | 2.731 µm |

Distance is measured with the maximum axis gap between rectangles. Demand uses the original track reservations with the 73-net and 93-buffer edits applied in order. No individual grid edge gained overflow. The via penalties tested were 22, 35, 60 and 120. The trial at 60 had the fewest transitions among the three matching the lowest excess demand. An independent OpenROAD reload verified placement and matching terminal flags. Gate-level Verilog matched exactly, as did 94,231 other guide lists containing 1,106,600 rectangles. Both new trees were independently expanded and checked. Timing and detailed routing on this two-net variant remain open. The 93-buffer trial stays in the queue.

## Reproduce

Use Python with assertions enabled. Run review.py with the original v4 run, the 93-buffer drive.guide and an output directory. For export.tcl supply the same drive.odb as /tmp/reference/trial.odb, measured/export/nets.txt at /tmp/input/nets.txt and a new /work. For bypass.py use the original grid, 73-net physical directory, 93-buffer physical directory, the new export directory, review.json, an empty output directory and the integer via penalty.

Place original.tsv and trial.tsv from that output in /work. Mount the parent drive.odb read-only at /tmp/db/5_1_grt.odb. Run patch.tcl in two OpenROAD sessions with REOPEN first 0 then 1. Use an isolated /tmp/local shared by both sessions. Keep the first and second logs and concatenate them into run.log. Run validate.py with the work directory containing trial.odb, routes.json, drive.guide, the pass 51 DRC report and a results directory. The CSV contains one row per signal per marker.
