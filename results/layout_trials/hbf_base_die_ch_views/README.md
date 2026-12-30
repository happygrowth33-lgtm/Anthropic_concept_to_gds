# HBF channel physical trial

The parent uses the frozen STAGES 0 netlist, seven accepted macros and the current boundaries of two unfinished blocks. The measured area is 643.68 × 2,488.32 µm. All nine macros occupy their planned locations. This is a floorplan and an isolated routing experiment. The default layout flow and its acceptance list have not changed.

## Parent inputs

- The parent netlist, constraints and source hashes are recorded in `measured/parent/inputs.json`. The standalone Liberty models from `child_model.tcl` use placement estimates. The database stages were 5_1_grt for hbf_dat v4 and 4_cts for hbf_rd_core c3.
- `check_child.py` compares each terminal of the LEF with its OpenDB rectangles, directions and Liberty pin list. The prior outlines were insufficient for a physical integration run. The replacements changed 2,609 and 4,246 signal pin locations respectively.
- `read_interfaces.tcl` and `interfaces.py` verify placement and count 17,261 two-terminal nets between distinct macros. Power, logic, fanouts and top ports are excluded. The length metric is the distance between pin centres along the axes. No extracted timing or routed length is implied.

## Facing M4 pins

Both windows run from 250 µm to 11 µm on the same 48 nm grid. Each child independently excludes power straps. The data side has 4,294 free tracks and the reader side 4,972. Uniform distribution on the two lists leaves just one of the 1,425 facing pairs aligned. The original distribution is reproduced exactly in `align.py`.

The variant with the reader fixed aligns 1,123 pairs. Matching both sides without the parent PDN aligns all 1,425 but creates conflicts for 276 nets among 887 nearby M4 power pads. The sample GDS includes 2,661 rectangles for those 887 pads including via enclosures. KLayout found 131 overlaps and 145 spacing markers. The independent project rule deck reported 516 markers. Those counts use different definitions.

`parent_window.tcl` reads the M4 shapes of the real 2_4_floorplan_pdn database. `align_with_pdn.py` excludes every incompatible track. Dynamic programming selects 1,425 legal positions in order, keeps a minimum pitch of 144 nm and minimizes total absolute reader displacement. The 3,320 remaining tracks have capacity for 1,439 pins at this pitch. The selected plan moves 1,424 data pins by up to 22.512 µm and 728 reader pins by up to 96 nm.

`window.tcl` applies the candidate to isolated 4_cts copies before routing. `inspect_window.tcl` reopens each database. `verify_window.py` checks all 11,252 terminal names, directions and shapes against the exported abstracts and verifies all other pin shapes are unchanged. The 1,425 direct routes have a total centre distance of 2,582.10 µm, compared with an initial lower bound of 18,817.86 µm. Changes to the internal wiring of the two blocks remain to be measured.

`wires.py` uses KLayout to emit and reopen the M4 sample at the actual coordinates. The corrected sample has no overlaps, no 24 nm minimum-spacing markers and zero markers in eight windows of the 266-rule project deck. This sample contains only M4 wires and local M4 power shapes. It excludes other signal wires, transistor layers, full power delivery and via cut layers. The two child layouts require fresh routing and extraction before the new locations can be promoted.

## Timing boundary

The existing boot and block macros exchange own and tb_ready on two separate aligned 8.724 µm connections. `ready_path.v` contains just those connections. It is an analysis harness. `ready_path.tcl` checks the three published corner libraries with one ideal clock. The zero-wire TT slack of −69.2739 ps agrees with the initial floorplan report within 0.01 ps. Applying 1.48308 fF per net from the nominal layer capacitance gives −70.7838 ps. This test excludes wire resistance and clock skew and cannot certify the channel. No handshake or timing exception was changed.

## Independent recheck

Run `python3 results/layout_trials/hbf_base_die_ch_views/recheck.py` from the repository. The standard-library check reconstructs the two power conflict counts from the recorded coordinates, checks plan order, pitch, coverage and movement, and checks the reports. The accompanying trial archive includes the three GDS files, OpenROAD checkpoints and timing logs. Use the guarded sample for the PDN-aware case. Replaying physical synthesis requires the corresponding original run databases and the project ORFS image.

## Follow-up checks

The channel's first global placement finished at iteration 309. The largest pre-resize timing miss is now on rst_chan_n, with 55 loads and −2,676.25 ps slack. The 69.27 ps deficit on the boot interface is the earlier zero-wire result. See `measured/timing/parent.json` for the separate stages.

On hbf_dat, the unchanged 4_cts constraints and placements give fw_data setup margin 344.1688 → 337.3900 ps and hold margin 255.4542 → 256.0410 ps at TT. The full-block worst setup and hold margins on that snapshot stayed at 44.8726 and 44.1254 ps. This excludes fresh route parasitics.

The two early abstract models in the channel baseline use the standard ASAP7 placement RC. The input-side comparison in `test_edges.tcl` uses the reader's long-wire RC from its frozen source and the actual 4_cts SDC. That SDC excludes hold from non-clock inputs. A missing reader bus hold result is left unmeasured and needs a hierarchical check. Do not treat either provisional model as signoff.
