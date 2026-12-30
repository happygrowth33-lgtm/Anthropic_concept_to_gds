# HBF base die channel timing

This experiment uses the original STAGES=0 parent and nine physical child views, including provisional timing views for hbf_dat and hbf_rd_core. It does not change RTL, SDC, macro locations, ports or the accepted jobs. The separate M4 alignment experiment is not included in these timing estimates.

The global placement maximum-delay failure was reset recovery at −2676.25 ps. The flow inserted 536 buffers. Replaying the same reset endpoint after detailed placement gave +438.91 ps. All unit values in the TSV files are nm, including OpenDB locations at 1000 DBU/µm.

| TT estimate | Parity bit 1 (ps) | Worst setup (ps) | Total negative setup (ps) | Worst hold (ps) |
|---|---:|---:|---:|---:|
| Detailed placement | −167.48 | −167.48 | −305.06 | +51.61 |
| Drive changes alone | −27.81 | −71.92 | −165.39 | +51.61 |
| Move nine gates | +207.61 | −71.92 | −137.58 | +51.61 |
| Move and resize | +200.79 | −71.92 | −137.58 | +51.61 |
| Move nine plus three on owed[2] | +207.61 | −71.92 | −79.75 | +51.61 |
| Original balanced CTS | +0.34 | −218.67 | −3317.14 | +40.11 |
| Recompute all 12 locations after CTS | +244.50 | −218.67 | −3317.14 | +40.11 |

Moving nine gates cuts the internal eight-net pin HPWL from 769.332 to 24.648 µm. All 19 affected nets together fall from 1580.045 to 369.970 µm. These are physical pin bounding boxes. Detailed routing and extraction could change the result.

The clocked comparison starts with the same propagated CTS clocks in both runs. CTS had already resized some gates. The dominant model arc is now hbf_blk clock to tb_ready at 996.93 ps, followed by 0.7423 ps on the interconnect to hbf_boot. The return handshake and incoming np_data at the provisional reader also miss timing. Revisit child timing and the capture budget before considering a change to the protocol. No exception was added.

## Reproduction

Use the parent checkpoints from the sibling hbf_base_die_ch_views study. Each OpenROAD process reads one unchanged database and SDC from /tmp/in selected by STEM, the exact 14 binary libraries from /tmp/libs, the frozen design Tcl from /tmp/flow, and these scripts from /tmp/diag. Give every run its own /tmp/out.

1. Run cone.tcl once per stage. Run plan.py with the resulting directory, a changes.tsv path and move, size or both. For the 12-gate move, run branch.py with the same coordinate directory, the nine-gate TSV and a new output path.
2. Run timing.tcl in fresh processes with and without changes.tsv. Run check.tcl on the selected move plans. Checks use the same check_placement -placeable -verbose command as ORFS. An additional unrestricted check flags the two locked macros u_adapter and u_link. Both origins are 108 nm off the standard cell row grid in the starting checkpoint. They have not moved.
3. At detailed placement, global_connect restored 1072 missing supply bindings on 536 buffers. At CTS it restored 728 on 364 cells. This confirms logical bindings only. Physical power connectivity, voltage drop and full design rules remain to be checked.
4. report.py and clocked.py summarize the paired timing logs. measured/ contains the three plans and summary records. figure.py renders the first move comparison.

The results are diagnostic. The post-CTS experiment has not been routed or adopted.
