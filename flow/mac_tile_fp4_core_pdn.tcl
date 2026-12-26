# M7 crosses the groups and feeds their M6; the cells beside and above them hang on M5. Stripes and vias in the form of
# pdn.tcl (clean in the kit's deck): M5 as narrow as a signal wire and on a track, vias between M6 and M7 80 nm apart.
source $::env(SCRIPTS_DIR)/util.tcl
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {top} -voltage_domains {CORE} -pins {M7}
add_pdn_stripe -grid {top} -layer {M1} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M2} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M5} -width {0.024} -spacing {0.072} -pitch {2.16} -offset {1.536}
add_pdn_stripe -grid {top} -layer {M6} -width {0.288} -spacing {0.096} -pitch {4.32} -offset {1.504}
add_pdn_stripe -grid {top} -layer {M7} -width {0.288} -spacing {0.096} -pitch {4.32} -offset {1.504}
add_pdn_connect -grid {top} -layers {M1 M2}
add_pdn_connect -grid {top} -layers {M2 M5}
add_pdn_connect -grid {top} -layers {M5 M6}
add_pdn_connect -grid {top} -layers {M6 M7} -cut_pitch 0.080
define_pdn_grid -macro -cells {pe_group_fp4} -halo {0.2 0.2 0.2 0.2} -voltage_domains {CORE} -name {groups}
add_pdn_connect -grid {groups} -layers {M6 M7} -cut_pitch 0.080
