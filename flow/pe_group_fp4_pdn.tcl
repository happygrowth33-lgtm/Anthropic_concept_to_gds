# M6 crosses the macros and feeds their M5; in every channel two stripes of M5 bring it down to the
# cells. The block above connects to M6. Stripes of M5 as in pdn.tcl: as narrow as a signal wire and on a
# track (0.012 + 0.048 i: VDD at 1.500, VSS at 3.420 um in every channel), so that the vias are as wide as their metal.
source $::env(SCRIPTS_DIR)/util.tcl
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {top} -voltage_domains {CORE} -pins {M6}
add_pdn_stripe -grid {top} -layer {M1} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M2} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M5} -width {0.024} -spacing {1.896} -pitch {97.2} -offset {0.960}
add_pdn_stripe -grid {top} -layer {M6} -width {0.288} -spacing {0.096} -pitch {4.32} -offset {1.504}
add_pdn_connect -grid {top} -layers {M1 M2}
add_pdn_connect -grid {top} -layers {M2 M5}
add_pdn_connect -grid {top} -layers {M5 M6}
define_pdn_grid -macro -cells {pe_row_fp4} -halo {0.2 0.2 0.2 0.2} -voltage_domains {CORE} -name {rows}
add_pdn_connect -grid {rows} -layers {M5 M6}
