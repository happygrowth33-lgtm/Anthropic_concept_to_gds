# BLOCK_grid_strategy.tcl of the kit (M5 stripes are the power pins), and the memory hangs on the M5 stripes above it
source $::env(PLATFORM_DIR)/openRoad/pdn/BLOCK_grid_strategy.tcl
define_pdn_grid -name {rams} -voltage_domains {CORE} -macro -orient {R0 R180 MX MY} -halo {0.5 0.5 0.5 0.5} -default
add_pdn_connect -grid {rams} -layers {M4 M5}
