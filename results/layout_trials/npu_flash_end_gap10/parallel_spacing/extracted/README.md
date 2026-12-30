# C3 lower-strip extraction and timing

This analysis applies to C3, layout e199964b7bde9cef. The later C3-U2 upper-strip edit has a different database. Neither layout has been approved.

## Database

Run paths.py with the unmodified parent DEF, the C3 DEF and an empty work directory. The script checks all named regular nets and produces 511 new rectangles and two 1 nm trims. Run OpenROAD on update.tcl with that directory mounted as /work and the original 6_final.odb mounted under /tmp/input. Leave ROUTE_PILOT unset. The script appends rectangles to 451 nets and replays two trimmed routes. All 358,799 instances and 29,430 logical nets remain in the database. The new DEF equals the C3 DEF byte for byte and the gate-level Verilog equals the input netlist. The physical pin drawings in the GDS use the same five earlier corrections as the reference. The placement check is inherited from the parent through a comparison of the complete DEF.

## Nominal results at 1,000 ps

Use postroute/address/repeaters/adapter/extract.tcl on that database, with the same ASAP7 rcx_patterns.rules. For each corner, mount postroute/window.tcl and postroute/address/trunk/time.tcl under /tmp and use the project's same signoff environment and three child macro models. Run extracted/time.tcl against the new database and SPEF. Timing and source log hashes are in measured/timing.json.

| Corner | Internal setup (ps) | Internal hold (ps) | Internal setup / hold failures | Worst input setup / hold (ps) | Slew failures |
|---|---:|---:|---:|---:|---:|
| FF | +152.902 | +0.127 | 0 / 0 | +17.8 / +101.6 | 0 |
| TT | +11.042 | +20.123 | 0 / 0 | −117.4 / +26.8 | 0 |
| SS | −440.769 | +5.753 | 443 / 0 | −324.6 / −186.1 | 2,448 |

All signoff metrics, 6,064 sampled path records per corner and the lists of negative internal endpoints matched the reference. This includes 187 slow-corner failures from the lane write outputs to link data. The worst slow-corner internal path ends on _14340_/ENA. A positive register hold margin does not establish interface closure.

## Rectangle sensitivity

OpenRCX reported extraction of 29,428 nets. The two SPEFs contained 29,402 D_NET records each and matched byte for byte except for the date. All 453 edited nets were present. The nominal extraction showed no response to these particular DEF rectangle changes. This result alone cannot resolve the effect of the added metal.

Run branches.py with the lower band, full C3 directory, work directory and a results directory. Use stub.tcl with TIPS set to control or candidate. Supply tips.tsv under /tmp and the respective original or C3 database under /tmp/input. The paired sensitivity views append 513 zero-extension centerline segments inside the corresponding metal footprints, with identical anchors in both views. The segments span 17,666 and 35,942 nm respectively. They are analysis models and must never replace the routed layout. Coupling changes can affect adjacent nets. Differences in this model are estimates, with no guarantee of an upper or lower bound.

Compare the two SPEFs with spef.py, passing both filenames, edits.json from paths.py and an output stem. Capacitance changed on the three clocks by +0.00294, +0.00566 and +0.00507 fF. All 450 edited signals also changed. There were 1,545 different D_NET records in total. Timing each sensitivity SPEF against the same C3 logic and constraints gave +0.127287 ps minimum internal FF hold in both cases. This margin is very small. Final timing, interface constraints, all physical rules and supply integrity still require review.
