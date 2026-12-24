# Buried rails only. GT3 has no tap cell that would connect them to a grid.
set_voltage_domain -name {CORE} -power {vdd} -ground {vss}
define_pdn_grid -name {grid} -voltage_domains {CORE}
add_pdn_stripe -grid {grid} -layer {BPR} -width {0.032} -pitch {0.144} -offset {0} -followpins
