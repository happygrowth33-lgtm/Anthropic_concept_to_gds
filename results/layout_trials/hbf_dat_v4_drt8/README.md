# hbf_dat V4 post-route trial

The original route stopped after detailed routing with four shorts and four spacing violations. The local checks in this directory use OpenROAD on the serialized block with no waived rules. The selected replacement is [seventh](measured/seventh.json). The original V4 database and acceptance results are unchanged.

| Measurement | Original V4 | Selected trial |
| --- | ---: | ---: |
| Markers in the 12 × 116 µm repair region | 8 | 0 |
| Combined length of the eight edited signals, µm | 724.073 | 769.337 |
| Via count on the edited signals | 317 | 327 |
| Design terminals on those signals | 18 | 18 |

The same regional check on the unmodified database reproduced the complete original router report byte for byte. A clean regional report does not establish whole-block closure.

## Reproducibility

1. Export the original route database with [reopen.tcl](reopen.tcl). Preserve the original DEF signal text in individual files for the nets listed in [nets.sha](candidates/nets.sha). The additional short vertical detour on net28759 is checked against its complete original [DEF fragment](candidates/net28759.def).
2. Run [pass7.py](pass7.py) with the original signals directory and an empty output directory. It generates the eight replacement routes and operation list. Each substitution has an exact source hash. The M7 handoff on net28759 moves by one track to separate two via stacks.
3. Apply [repair.tcl](repair.tcl) to a separate copy. Reopen the result with [check_large.tcl](check_large.tcl) and set DB_COORDS to 1 to use the 103000,163000 to 115000,279000 database-unit box. The original and trial use the same DBU and routing layers.
4. [check_paths.py](check_paths.py) compares every DEF byte outside the eight nets, all terminal lists, all planned wire and via operations, the connections at branch taps, the replacement anchors and the re-exported Verilog. [grid.py](grid.py) checks the 68 added wire centrelines against the source DEF TRACKS arrays. The [selected trial](measured/seventh-grid.json) eliminates the 32 nm displacement found in the [earlier version](measured/sixth-grid.json).
5. The full unpartitioned router check on the earlier candidate hit the memory limit. [window.tcl](window.tcl) and [coverage2.py](coverage2.py) provide a separate 4 × 32 window check with 2 µm of overlap at each internal boundary. Only a completed coverage record establishes that all 128 windows finished.

## Timing and remaining work

[OpenRCX on the original route](measured/basis-tt.json) and [a fresh extraction on the selected trial](measured/seventh-tt.json) use the same 24 libraries, 1 GHz constraints and process corner. The [matched comparison](measured/seventh-comparison.json) gives the following results.

| Metric at TT, ps | V4 route | Selected route | Change |
| --- | ---: | ---: | ---: |
| Worst setup slack | −19.6950 | −19.6910 | +0.0040 |
| Worst hold slack | −12.3042 | −2.7794 | +9.5248 |
| Total negative setup slack | −43.5078 | −52.7407 | −9.2329 |

Worst hold improved, but setup violations grew in aggregate. The worst setup path ends at the enable of splitgate__115027__33736. The worst hold path is write address bit 0 at the free-list SRAM. Both extractions report 805 unannotated drivers and zero partly annotated drivers. The virtual I/O clock remains ideal. OpenSTA ignored the unsupported display field `nets`.

The [filled stream and readback](stream/README.md) retain the selected signal routes. The whole-block routing check, full GDS rule checks and acceptance gates are still separate work. The [single-cell hold screen](hold/one.tcl) uses an isolated copy of the pre-fill database and does not alter this stream.

## Follow-on experiments

The [fast corner](hold/fast-corner.md) report compares three hold configurations. The [setup and transition study](setup/README.md) records the timing of the separate buffer alternatives and the geometry of two alternate net30864 routes. Each starts from the specific checkpoint in its report. The second net30864 replacement is delivered as a pre-fill DEF. It has no changes to the Hold1 cell, the planner buffers or the attention design. None of these experiments replace a project-approved checkpoint.

The [extracted Short2 report](setup/measured/short-tt.json) now covers the second route at TT. One transition violation cleared with fresh parasitics, reducing the count to 197. The [SRAM channel study](fast/README.md) records the additional 12 signals, their separate pre-fill checks and the rejected clock-buffer experiment. None of those additional changes are in the Short2 DEF.
