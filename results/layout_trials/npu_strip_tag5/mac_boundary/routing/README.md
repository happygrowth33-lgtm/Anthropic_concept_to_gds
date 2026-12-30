# Five-bit MAC route input

This is the physical database from the parent folder. The three fixed M2 nets remain in the database. Load the six binary TT libraries at /tmp/libs and the verified tag5.odb and mac.sdc at /tmp/mac. Mount this directory at /tmp/design. Use a fresh /work for each step.

Run OpenROAD on input.tcl. Compare the ports.txt, cells.tsv and rows.tsv hashes with the original five-bit exports and run placement.py on the export directory. The independent checker covers all 56,129 component boxes, 11,149 site rows and four deliberately injected placement faults. Every fault must be detected. The 47,858 guided nets have 458,427 rectangles. No multi-terminal signal net lacks both wires and guides.

The separate OpenROAD check_placement exceeded the memory guard during preparation. The detailed route starts with a repeat of that check under the larger routing memory allowance. Run detail.tcl only on the physical database. It preserves the original eight-bit checkpoint and writes a separate trial. Timing, whole-chip rule checks and approval remain open.
