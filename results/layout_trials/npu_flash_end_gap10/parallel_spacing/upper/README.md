# FLASH upper routing on the C3 parent

The combined C3-U2 study, layout 6838c1aa9f5ea0f8, starts with the C3 lower-strip candidate. It leaves all of its geometry intact and appends 3,644 rectangles on 2,445 regular signal nets in the upper part of the chip. The added length is 130.768 µm. The upper edits avoid power, ground and all 431 clock nets and keep a 120 nm margin from the six fixed macro rectangles. The earlier three lower clock changes remain. No vias, macro locations or logic changed.

The upper projection includes top-level M4 and M5 tracks and via enclosures. It covers y from 1,096 to 1,346.544 µm over 198 windows, with a 2 µm check halo. The 20 local rules gave 8,802 markers on C3, then 398 and 62. All 62 remaining rule and box combinations occur in the reference projection. There are 19 signal pairs, 11 clock pairs and one clock-to-ground pair. The lower 66-window region has the same zero-marker result as C3. These regions omit macro interiors and the middle strip. Full 266-rule verification, combined timing and power integrity remain open.

## Reproduce from the selected C3 stream

1. Use top.py with the full C3 GDS and an empty directory. Run check.py with the resulting upper.gds and upper.json using the project mdrc and drc_asap7 modules.
2. Run solve.py with the C3 DEF, that directory and add.json. Use overlay_top.py with upper.gds and add.json to create u1.gds. Repeat check.py for u1.json.
3. Run refine.py with the C3 DEF, the same directory, add.json, u1.json and add2.json. This pass tests the edited tip independently of the opposite end. Apply add2.json to the original upper.gds, then check u2.gds and u2.json. Preserve refine.log for the matched pairs.
4. Run emit.py with the C3 full directory, add2.json and combined/full. Run ops.py with the C3 DEF, add2.json and combined/full. Copy ops.tsv into combined/odb, mount this as /work, mount the C3 database under /tmp/input and run OpenROAD on apply.tcl. The emitted DEF must equal the combined DEF and Verilog must equal the C3 gate netlist. The changed geometry has no additional placement, timing or power claims.
5. Reproject the combined stream into combined/reload with top.py. Compare the upper GDS byte for byte. Use the same parent connect.py input netlist, macro LEFs and top LEF, with the combined GDS, saving the report under combined/test. Run audit_top.py with the C3 root, the upper work directory and an empty output directory.

The complete GDS check matched all 29,585 connectivity nets and 786,775 pins. It retained the 28 nm M2 fragment from the original. The measured directory contains the remaining pairs and local markers, all upper rectangle locations and the file hashes. The different counts of OpenDB regular nets and GDS connectivity nets use the respective tools' definitions.
