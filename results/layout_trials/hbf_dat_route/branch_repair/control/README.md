# HBF_DAT control paths after the 93-buffer trial

Use the saved guide-based candidate in ../enable and the same macro libraries and source hashes. The command in the project root is

    python3 -B results/layout_trials/hbf_dat_route/branch_repair/control/scan.py results/layout_trials/global_corner ROOTFS LAY_HOME ENABLE_WORK PROBE_DIR SS

Run again with FF. Put scan.py and scan.tcl in PROBE_DIR. Each corner has its own directory. Collect stdout and stderr in the corner's probe.log under the same external memory monitor, then run review.py PROBE_DIR OUTPUT.

The SS query requests up to 1,536 endpoints per path group. OpenSTA returned 4,608 distinct endpoints, including 1,264 negative setup slacks. Of these, 938 launch from the o_valid register of u_wr.u_ld.u_enc0. The worst setup path begins at op[1] and ends at ec_plane[0]. These are two distinct targets for future work. The five through-pin queries have overlapping endpoint sets, so their counts cannot be added. The smallest FF hold slack returned by those queries is +135.406 ps. This figure covers only the selected branches. The block-wide estimate is still +19.21 ps in FF. Extracted timing remains open.
