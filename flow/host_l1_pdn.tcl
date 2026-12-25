# Power of the level-1 macros of `host`: M5 stripes feed the rails and are the power pins, M6 of the block above joins them. As the kit's
# BLOCK_grid_strategy, but clean in the kit's own deck (die, 09:29): M5 as narrow as a signal wire and on a track, no ring, and twice as
# many stripes because they are thinner. The rest is in hbf_die_pdn_post.tcl.
# The common file is flow/pdn.tcl since 10:39 (the same grid); this one stays for hbf_wr_dir.mk and npu_hard.mk, which use it.
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {top} -voltage_domains {CORE} -pins {M5}
add_pdn_stripe -grid {top} -layer {M1} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M2} -width {0.018} -pitch {0.54} -offset {0} -followpins
# the first track 0.25 um or more inside the core: 0.276 for a core that begins at 1.08
set x0 [ord::dbu_to_microns [[[ord::get_db_block] getCoreArea] xMin]]
set off [format %.3f [expr {0.012 + 0.048 * ceil(($x0 + 0.25 - 0.012) / 0.048 - 1e-6) - $x0}]]
add_pdn_stripe -grid {top} -layer {M5} -width {0.024} -spacing {0.072} -pitch {2.688} -offset $off
add_pdn_connect -grid {top} -layers {M1 M2}
add_pdn_connect -grid {top} -layers {M2 M5}
