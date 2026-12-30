read_db $::env(EDGE_DB)
if {[llength [[ord::get_db_block] getInsts]]!=64978} {error "wrong parent"}
set script [file dirname [info script]]
source $script/ram_apply.tcl
source $script/ram_swap.tcl
source $script/leaf_apply.tcl
if {[llength [$db getInsts]]!=64980} {error "wrong count"}
check_placement -verbose
puts "BUS_DPL_OK"
write_db $::env(RAM_EXTRA)/short.odb
puts "BUS_APPLIED"
