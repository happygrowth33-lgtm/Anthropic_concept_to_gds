# Level 4 (npu_channel): vertical M9 straps over the M8 power pins of npu_strip and npu_flash_end.
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {top} -voltage_domains {CORE} -pins {M9}
add_pdn_stripe -grid {top} -layer {M9} -width {1.6} -spacing {1.4} -pitch {6.0} -offset {1.0}
define_pdn_grid -name {blocks} -voltage_domains {CORE} -macro -cells $::env(MACROS) -orient {R0 MX} -halo {0.2 0.2 0.2 0.2}
add_pdn_connect -grid {blocks} -layers {M8 M9}
