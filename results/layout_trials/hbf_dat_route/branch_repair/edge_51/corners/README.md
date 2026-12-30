# HBF_DAT timing with two SRAM-edge detours

A comparison of the 93-buffer revision with the same placement and just two
guide lists changed. The candidate targets two boxes reported after pass 51
of the independent v4 route. These are OpenROAD global-routing estimates at
1,000 ps with a 20% pin budget. The separate checks recorded here follow the
guide-only measurements in the parent directory.

| Corner | Common setup WNS (ps) | Hold WNS (ps) | Address setup failures | Enable setup failures |
|---|---:|---:|---:|---:|
| SS | −171.9238 | +63.2093 | 2 / 88 | 0 / 9 |
| TT | +12.9564 | +35.4508 | 0 / 88 | 0 / 9 |
| FF | +105.3845 | +19.2050 | 0 / 88 | 0 / 9 |

All three full block reports match the prior revision on the measured
metrics. The 582 endpoint checks (97 pins × 2 checks × 3 corners) also match
at the precision printed by OpenROAD. The worst remaining SS address setup
slack is −5.67335 ps. The smallest new setup and hold margins at the two
queried sinks are +299.805511 and +222.944824 ps. Their largest loss of
margin is 6.746491 ps on the SS setup path through net20906.

The two guides reduce modeled congested edges from 969 to 955 and estimated
overflow from 1,043 to 1,028. The two nets need 50 guide transitions in the
new model, up from 42. Retain this as an alternative for detailed routing.
No short clearance or block acceptance is inferred from the guide model.
The primary v4 run and its pending 93-buffer trial are unchanged.

## Evidence and replay

The two ODB hashes identify the reference and the candidate. Run run.py for
each corner and mode using the arguments in its main entry point and the
original ORFS tree. Capture the complete monitor and Tcl logs as probe.log.
The cross mode runs the full reference Tcl with the two additional sink
queries. The reference mode repeats its clock and port constraints and the
same sink queries, checking that common WNS, TNS and tree latencies reproduce
the earlier report. Read paths.csv for individual slack changes. The
archived comparison can be checked with Python 3.11 or later, from the
unpacked evidence root, using

    python3 -B hbf_dat_route/branch_repair/edge_51/corners/screen.py reference runs SS FF TT

Keep Python assertions enabled. The replay verifies the timing logs and
manifests. Independent generation of the original ODBs needs the layout
workspace, design kit and OpenROAD.
