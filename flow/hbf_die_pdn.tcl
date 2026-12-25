# Power of the macros that belong to the die itself (hbf_die_aon, hbf_die_band, hbf_die_pins): few cells on much area.
# M5 feeds the rails, M6 joins it with M7, whose stripes are the power pins for M8 of the die. The stripes end at the core,
# 1.08 um from the edge, so a pin at the edge may stand anywhere.
# Clean in the kit's deck (die/pdn_trial): M5 as narrow as a signal wire and on a track, so that its vias are as wide as it is
# (V4.M5.AUX.2, V2.M3.AUX.2); the vias of M6 and M7 80 nm apart (V6.S.1-2-3); the rest is in hbf_die_pdn_post.tcl.
set p5 5.376
set p7 [expr {[info exists ::env(PDN_PITCH)] ? $::env(PDN_PITCH) : 10.8}]
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {top} -voltage_domains {CORE} -pins {M7}
add_pdn_stripe -grid {top} -layer {M1} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M2} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M5} -width {0.024} -spacing {0.072} -pitch $p5 -offset {0.276}
add_pdn_stripe -grid {top} -layer {M6} -width {0.288} -spacing {0.096} -pitch $p7 -offset {0.513}
add_pdn_stripe -grid {top} -layer {M7} -width {0.288} -spacing {0.096} -pitch $p7 -offset {1.504}
add_pdn_connect -grid {top} -layers {M1 M2}
add_pdn_connect -grid {top} -layers {M2 M5}
add_pdn_connect -grid {top} -layers {M5 M6}
add_pdn_connect -grid {top} -layers {M6 M7} -cut_pitch 0.080
