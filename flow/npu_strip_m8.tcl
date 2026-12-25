# Straps of M8 over everything, pitch and width of npu_strip_pdn.tcl; they hang on the M7 pins of the blocks
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {top} -voltage_domains {CORE} -pins {M8}
add_pdn_stripe -grid {top} -layer {M8} -width {0.48} -spacing {1.68} -pitch {4.32} -offset {1.08}
define_pdn_grid -name {blocks} -voltage_domains {CORE} -macro -cells $::env(MACROS) -orient {R0 MX} -halo {0.2 0.2 0.2 0.2}
add_pdn_connect -grid {blocks} -layers {M7 M8}
