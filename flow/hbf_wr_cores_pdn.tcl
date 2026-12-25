# Level 2: the cells hang on M5 stripes, which also run over the memories (nothing in them above M4) and feed their M4 rails; M6 joins
# them, M7 has the power pins. Hard macros of ours keep M5 for themselves: M6 feeds their M5 stripes.
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {top} -voltage_domains {CORE} -pins {M7}
add_pdn_stripe -grid {top} -layer {M1} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M2} -width {0.018} -pitch {0.54} -offset {0} -followpins
# the macros stand so that every narrow channel between them gets a pair of these stripes: checked by lay/write/place.py
add_pdn_stripe -grid {top} -layer {M5} -width {0.12} -spacing {0.072} -pitch {2.16} -offset {0.42}
add_pdn_stripe -grid {top} -layer {M6} -width {0.288} -spacing {0.096} -pitch {4.32} -offset {1.504}
add_pdn_stripe -grid {top} -layer {M7} -width {0.288} -spacing {0.096} -pitch {4.32} -offset {1.504}
add_pdn_connect -grid {top} -layers {M1 M2}
add_pdn_connect -grid {top} -layers {M2 M5}
add_pdn_connect -grid {top} -layers {M5 M6}
add_pdn_connect -grid {top} -layers {M6 M7}
define_pdn_grid -name {rams} -voltage_domains {CORE} -macro -default -orient {R0 R180 MX MY} -halo {0.5 0.5 0.5 0.5}
add_pdn_connect -grid {rams} -layers {M4 M5}
if {[info exists ::env(MACROS)] && $::env(MACROS) ne ""} {
  define_pdn_grid -name {blocks} -voltage_domains {CORE} -macro -cells $::env(MACROS) -orient {R0 R180 MX MY} -halo {0.2 0.2 0.2 0.2}
  add_pdn_connect -grid {blocks} -layers {M5 M6}
}
