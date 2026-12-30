# Edge A timing and routing experiments

The selected **upper** checkpoint is a private 1 GHz global route for npu_edge_a. It retains the original clock tree. It has passed the detailed routing input checks and is queued behind edge B. It has no detailed routing result or final acceptance yet.

## Timing at the chosen checkpoint

The [corner comparison](measured/summary.json) uses the same RTL, constraints, Liberty models and propagated clocks for all four stages. The common check reserves 200 ps at each boundary. The native constraints reserve 500 ps on the data inputs and 280 ps on the control inputs. All slacks are in ps. The delays use GRT parasitic estimates.

| Corner | Common setup | Native setup | Hold | Slew violations | Over 10% | Capacitance | Fanout |
|---|---:|---:|---:|---:|---:|---:|---:|
| TT | +14.26 | −213.59 | +42.44 | 3 | 1 | 0 | 0 |
| FF | +142.64 | −79.95 | +3.11 | 1 | 1 | 0 | 0 |
| SS | −357.90 | −599.16 | +88.88 | 221 | 119 | 0 | 0 |

The TT slew limit is 320 ps. The two u_a.mem D pins measure 337.2 ps each. The clock input clkbuf_3_2_0_clk_regs/A measures 589.2 ps and exceeds the project's warning threshold. The minimum FF hold margin needs checking with extracted delays. See the [TT pin comparison](measured/slew-KO.csv) and [full corner table](measured/corners-KO.csv).

## Changes from the previous control trial

1. **balanced** removed two unbranched identity buffers on the f_v[2] and f_v[3] control paths. It added 51 BUFx2 cells on 13 chains covering 14 failing FF hold endpoints. The design grew from 64,928 to 64,977 cells. Common TT setup improved from −23.92 to +6.40 ps and FF hold improved from −46.54 to +3.11 ps.
2. **slew** changed the guides of 90 signal nets serving 94 slow pins. TT slew violations fell from 97 to 6. Common TT setup improved to +14.26 ps. FF hold stayed at +3.11 ps.
3. **upper** rerouted the wire segments of three of those signals on M6 and M7. The access vias and original terminal boxes remain in place. The 90 signal guides now total 11.157 mm compared with 25.502 mm before the signal edits. Three TT slew violations remain.

The [rejected clock trial](measured/rejected-clock.json) branched from **slew**. It modified the guides of four data nets and a clock net. The TT common setup fell to −77.16 ps. The TT hold check found 84 negative endpoints, reaching −129.25 ps. FF hold reached −135.16 ps. The clock changes are excluded from **upper**.

## Checks and replay

* The endpoint audit in paths.tcl collects a bounded group of near-critical paths. The full WNS and TNS come from OpenSTA. A sampled path count can understate the number of failing endpoints at SS.
* select.py and inventory.tcl collect the reference paths, placements, guide boxes and pin geometry. balance.py plans identity buffer edits with the existing track capacity maps. apply.tcl changes a private database. validate.py compares the normalized netlists, retained cell geometry, supply assignments and reopened guides. This is a structural comparison of the buffer edits. Final equivalence proofs remain outstanding.
* slew.py, signal.tcl, upper.py and clock.tcl generate and apply the signal guide trials. refine_tree.py records the separate clock experiment. report.py verifies the reopened guides, coverage of 2,048 data inputs and 68 timed control endpoints, and the unchanged timing inputs. The directional track estimate adds no new overfull edges. It does not model detailed via access or metal spacing.
* merge.py combines the guide revisions. The [preflight log](measured/preflight.log) covers 32,019 data connections, 108 control connections including 16 SRAM enables, 4,313 removed buffers, 51 inserted buffers, 980 nets, 12,354 guide objects and 1,969 terminal boxes. The closure package includes the corresponding edge TSV files. Mount that folder at /tmp/edge for preflight.tcl after reading the packaged database with the project OpenROAD version.
* Detailed routing, extracted timing, rule checks, connectivity, equivalence, activity tests and power grid checks remain before approval. The SRAM views are research abstractions.
