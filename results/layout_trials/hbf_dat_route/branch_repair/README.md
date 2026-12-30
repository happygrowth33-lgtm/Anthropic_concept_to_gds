# HBF_DAT SRAM address trial

The baseline is the [73-net guided checkpoint](../slew_ss/README.md) at 1,000 ps. This directory records two isolated OpenROAD experiments. The original v4 routing job runs separately. No accepted run, RTL, SDC, clock topology, memory interface or macro placement was changed.

## Scope of the measurements

The 11 bits of u_wr.dr_a feed 8 ram2p_2048x128 data arrays. The table of 88 pins excludes read enable, write controls and the other memories. The baseline scan covers all 8 destinations of bit 1 and six branches. The two address experiments separately cover all 88 destinations at SS, TT and FF. Blanks in the baseline columns indicate unmeasured pins.

1. The first copy bypasses 80 noninverting delay buffers before the address inverters and two on an additional leg of bit 1. For every cut, the DB checks each hop, cell master, net type, driver, sole sink and old guide. Routing uses the directional capacity grid with the 73 prior changes already reserved. Only one local two-terminal connection retains its shared access. The other 11 merged nets have new guide trees. Length for the selected segments is 162.45 µm before and 75.81 µm after. Via transitions drop from 336 to 51, counting one per local connection. The modeled excess stays at 1,043 tracks across 969 overfull edges. A nonzero estimated overflow remains.
2. The next copy changes 17 cell strengths within empty placement sites. The targeted cones include the late memory inputs and the planner control path. An exploratory 19-cell variant was rejected because OpenROAD could not associate four pins with their estimated routes. Both affected cells, _065704_ and place24999, revert to their original masters and positions. The [warning list](measured/drive/missing.log) belongs to that rejected variant. All accepted comparisons require identical warning lists to the reference.

The 17-cell variant improves the SS common setup WNS from −254.3837 to −189.5631 ps. The address leg that was previously worst improves from −254.38374 to −5.67335 ps. Three address inputs still have negative SS slack. The worst whole-block path now terminates at the read-enable pin of bank 0, column 3. The control and address modifications do not establish whole-block timing closure.

## Checks and reproduction

Use Python 3.12 with assertions enabled, NumPy and the matching ORFS root. The Tcl files use the same root layout as the other guided trials. The parent process mounts the ORFS root read-only, the prior trial directory at /tmp/reference, analysis inputs at /tmp/input, the isolated candidate folder at /tmp/local, these sources at /tmp/eco and an individual writable result directory at /work. No tool modifies the input DB.

- Run cone.py and choose.py on the prior write_verilog export. export.tcl obtains the database terminals and guides. plan_eco.py takes the work folder, directional-grid directory, prior physical folder and output directory.
- Apply eco.tcl and reopen.tcl in independent OpenROAD sessions. verify_eco.py compares every Verilog line with the exact buffer substitutions, traces all 88 pins and compares every other guide rectangle. equivalence.py uses the three Liberty libraries to prove the local Boolean cuts with Yosys SAT.
- drive/pick.py, geometry.tcl, slots.py and drive_plan.py inspect the available space and M1 pin geometry. drive/refine/filter.py excludes the two rejected cells. drive/apply.tcl and reopen.tcl select and recheck masters without changing guides. drive/verify.py checks the complete netlist delta and proves each substitution with the corresponding Liberty cells.
- measure.py appends read-only endpoint queries to the project GRT timing script. compare_bus.py verifies matched sources, constraints, libraries, diagnostics, clock latencies, endpoint sets and launch pins. The comparison uses the common I/O budget of 200 ps. A separate preflight with the original SDC reads 85 guide lists, 179 flagged accesses and 1,652 rectangles. The virtual I/O clock retains the existing STA-0450 warning in this preflight.
- marker_review.py compares the original pass 46 boxes with pass 41 and measures the distance to same-layer guides. A signal appearing in a box does not predict whether the revised layout clears the violation.

Logs and CSVs are under [measured](measured). The follow-up under enable is separate from these two address trials. Full detailed routing, extracted timing and whole-design signoff are outstanding. The project uses abstract SRAM models.
