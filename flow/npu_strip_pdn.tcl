# Level 3 of the compute die: like the base die's strip (hbf_base_die_ch_pdn.tcl), M8 straps over everything are the power pins; M5 and M7 with the
# pitch and phase of the cores (npu_cores.mk), whose frame begins 5.184 um behind ours: so the same tracks are free for the joints.
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {top} -voltage_domains {CORE} -pins {M8}
add_pdn_stripe -grid {top} -layer {M1} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M2} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M5} -width {0.024} -spacing {0.072} -pitch {4.32} -offset {1.374}
add_pdn_stripe -grid {top} -layer {M6} -width {0.288} -spacing {0.096} -pitch {8.64} -offset {4.509}
add_pdn_stripe -grid {top} -layer {M7} -width {0.288} -spacing {0.096} -pitch {5.4} -offset {1.558}
add_pdn_stripe -grid {top} -layer {M8} -width {0.48} -spacing {1.68} -pitch {4.32} -offset {1.08}
add_pdn_connect -grid {top} -layers {M1 M2}
add_pdn_connect -grid {top} -layers {M2 M5}
add_pdn_connect -grid {top} -layers {M5 M6}
add_pdn_connect -grid {top} -layers {M6 M7} -cut_pitch 0.080
add_pdn_connect -grid {top} -layers {M7 M8}
define_pdn_grid -name {cores} -voltage_domains {CORE} -macro -cells $::env(MACROS) -halo {0.2 0.2 0.2 0.2}
add_pdn_connect -grid {cores} -layers {M7 M8}
