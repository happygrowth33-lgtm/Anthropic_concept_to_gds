read_db $::env(EDGE_DB)
if {[llength [[ord::get_db_block] getInsts]]!=64978} {error "wrong parent"}
source [file join [file dirname [info script]] ram_apply.tcl]
source [file join [file dirname [info script]] ram_swap.tcl]
check_placement -verbose
puts "BUS_DPL_OK"
write_db $dst/short.odb
puts "BUS_APPLIED"
