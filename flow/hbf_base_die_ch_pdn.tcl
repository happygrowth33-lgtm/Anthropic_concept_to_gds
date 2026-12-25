# Level 3: the flat cells hang on M5, M6 and M7 stripes like in the cores; M8 straps cross everything, feed the M7 stripes of the cores
# and are the power pins of the strip. VDD and VSS in turns, a strap every 2.16 um; the die (level 4) comes from above with M9.
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {top} -voltage_domains {CORE} -pins {M8}
add_pdn_stripe -grid {top} -layer {M1} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M2} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M5} -width {0.12} -spacing {0.072} -pitch {4.32} -offset {1.50}
add_pdn_stripe -grid {top} -layer {M6} -width {0.288} -spacing {0.096} -pitch {4.32} -offset {1.504}
add_pdn_stripe -grid {top} -layer {M7} -width {0.288} -spacing {0.096} -pitch {4.32} -offset {1.504}
add_pdn_stripe -grid {top} -layer {M8} -width {0.48} -spacing {1.68} -pitch {4.32} -offset {1.08}
add_pdn_connect -grid {top} -layers {M1 M2}
add_pdn_connect -grid {top} -layers {M2 M5}
add_pdn_connect -grid {top} -layers {M5 M6}
add_pdn_connect -grid {top} -layers {M6 M7}
add_pdn_connect -grid {top} -layers {M7 M8}
define_pdn_grid -name {cores} -voltage_domains {CORE} -macro -cells $::env(MACROS) -halo {0.2 0.2 0.2 0.2}
add_pdn_connect -grid {cores} -layers {M7 M8}
