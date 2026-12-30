# Apply the very same operation to a disposable copy of the full design.
read_db $::env(EDGE_DB)
if {[llength [[ord::get_db_block] getInsts]]!=64977} {error "wrong design"}
source [file join [file dirname [info script]] apply.tcl]
if {[llength [$db getInsts]]!=64978} {error "wrong added count"}
check_placement -verbose
puts "BUS_DPL_OK"
write_db $dst/short.odb
puts "BUS_APPLIED"
