# npu_strip trial with 5-bit MAC tags

The baseline strip drives a five-bit tag into each of two eight-bit MAC outlines. Synthesis inserted three TIELO cells per tile for the upper inputs. They have no placement in the strip's macro-only floorplan. The RTL of the strip already requests a five-bit MAC with its current configuration. The hard macro interface had a different width.

## Parent routing follow-up

The [strip and channel experiment](parent_gds/README.md) found two open MAC clocks in the original routed DEF. Both are repaired in the current generator. Use the corrected DEF and ODB for further work. The earlier pair counts below did not detect disconnected wire segments.

## Physical MAC boundary follow-up

The [five-bit MAC checkpoint](mac_boundary/README.md) now implements the projected interface after global routing. It retains the original state, moves the constant-drive function inside each MAC, and matches the parent at both placements. The trial Liberty remains provisional. The sections below describe the earlier projection and its original checks.

## Logic check

Run `bash results/layout_trials/npu_strip_tag5/verify.sh /tmp/mac-tag-trial` from the repository root in the ORFS Yosys environment. Use a fresh destination, the same PE group Liberty file and the original eight-bit outline. The command elaborates both MAC versions, checks the five-bit pin list, generates a test outline, then runs a SAT comparison and a swapped-bit negative control.

The comparison cuts the two designs at all state elements and four identical PE groups. It checks matching flop types, polarities and corresponding register names. All primary inputs, 7,024 retained state bits and PE outputs are shared. The three extra input bits and 15 extra state bits in the eight-bit design are arbitrary. The SAT proof compares 24,943 bits across the visible outputs, next-state data, clock and asynchronous controls, and PE inputs. This establishes one-step correspondence for matching current states and thus preserves the matching-state relation. The swapped lowest two y_tag bits must give a counterexample. The four PE groups themselves are assumed identical. Uninitialized state is not reset by this check.

## Physical scope

The trial outline is a projection of the existing LEF and typical Liberty onto the elaborated five-bit port list. It preserves coordinates of the other 6,695 signal pins and the power pins. It does not create a GDS or characterize a new library. The parent and the active eight-bit MAC layout are unchanged.

Use the same sources and seven outline macros as `npu_strip_asap7_1000_cg_probe` in a new run. Substitute the generated `mac_tile_fp4_core` outline path as the last MACROS entry. Run the standard ASAP7 synthesis and placement through `4_cts` with a 1,000 ps clock and the existing 2,600 ps I/O budget. The strip's custom flow passes CTS through. Load the isolated result as `/work`, its sources as `/proj` and these scripts as `/tmp/tests`. Run `check.tcl` with OpenROAD. The test requires all 15 macros placed, all ten tag inputs driven, and no loose cells. Use `wires.tcl` with a writable `/tmp/trial` to check and draw the planned point-to-point nets in a separate DB.

Integration requires a physical five-bit tile with matching pin locations or a separate resolution for the six ties. In particular, a change to the number of control pins in the current placement script can redistribute the retained pins. Recheck all pin coordinates, final equivalence and physical rules with real child layouts before using this beyond a trial.

## Checkpoint-aligned signal trial

The original abstracts used for the first tag-width experiment have stale geometry. The corrected trial uses the following run checkpoints in `build/lay/runs`. The raw signal coordinates and synthesized strip netlist are included in the separate physical trial archive.

| Block | Run | Input |
| --- | --- | --- |
| MAC | mac_tile_fp4_core_asap7_1000_ROWS32XA_W12 | 5_1_grt |
| Segment | npu_act_seg_asap7_1000_cg | 4_cts |
| HBM | npu_hbm_end_asap7_1000_cg_stagger | 4_cts |
| Spine | npu_spine_asap7_1000_cg_depth1 | 4_cts |
| Middle | npu_mid_core_asap7_1000_cg_routed_children | 4_cts |
| Edge A | npu_edge_a_asap7_1000_cg_corner | 5_1_grt |
| Edge B | npu_edge_b_asap7_1000_cg | 5_1_grt |

Run `export_pins.tcl` for each checkpoint with `INPUT_ODB` pointing to the database. Store text as `<block>.txt` except for `npu_edge_a_corner.txt`. From the project root, run `audit_pins.py <pin-directory> <strip5.json> <out-directory>` with Python 3. It checks the elaborated pin names, widths and alignment of the internal signal pairs against both sets of coordinates. It counts repeated macros separately in the pin-pair totals. Run `refresh_lef.py <pin-directory> <trial-tile-directory> <new-directory>` for the updated abstracts. This step verifies 64,777 signal pin rectangles across seven unique macro types. Supply pins retain the original outline model.

The signal-only assembly uses the five-bit strip's synthesized netlist at `/work/results/asap7/npu_strip/base/1_2_yosys.v`, the refreshed outline directory at `/tmp/refs`, the project under `/proj` and a writable `/tmp/trial`. Run `assemble.tcl` with BLOCK and DESIGN_NAME set to npu_strip. In a new scratch tree, use its placed.odb as the placement input to `wires.tcl`. Finally set TRIAL_DIR to the saved result directory and run `reopen.tcl` in a fresh OpenROAD process. The DEF and ODB are **signal-only trial files**. They are not power-routed or signed off.

The alignment check found 4,793 incompatible internal pin pairs in the old outlines and zero in the updated ones. The fresh read of the routed trial counted 66,108 internal pairs and 12,032 external pairs. Of these, 73,989 have a wire and 4,151 overlay a port on an identical pin box and layer. There are also 848 singleton macro outputs. This count checks for missing wire objects and validates coincident geometry. It does not establish wire continuity, physical-rule compliance or timing closure.

## Trial with the strip power grid

The second physical run uses the same 5-bit synthesis and updated abstracts. It places the 15 macros and creates the project power grid through the normal strip flow. Run wires.tcl over the resulting 4_cts database. Reload the saved ODB with reopen.tcl. The signal NETS section in the two DEF files is byte-identical. All 78,140 pairs are accounted for, comprising 73,989 wires and 4,151 coincident pins. The first placement with stale signal coordinates is retained as a negative check with 4,793 misaligned pairs.

Run `python3 verify_pdn.py <DEF> <directory-containing-seven-LEFs> <output.json>` to inspect the M7–M8 power contacts. It applies each N or FS transform from the DEF before checking the via arrays. The 1,894 abstract M7 power rectangles and 3,053 M8 rails all have contacts. There are 412,212 arrays, with at least 15 per M7 rectangle. No same-net overlap was missing an array. Review the model limits above. The MAC is a 5-bit interface projection, several child blocks use intermediate physical views, and their internal supplies have yet to be verified. Full signal and power connectivity, full-layout DRC, IR drop and timing remain open.
