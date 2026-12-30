read_db /tmp/input/6_final.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_flash_end" || [llength [$b getInsts]]!=358802 || [llength [$b getNets]]!=29430 || ![design_is_routed]} {error "wrong database"}
check_placement -verbose
puts "DRIVE_PLACED 358802"
