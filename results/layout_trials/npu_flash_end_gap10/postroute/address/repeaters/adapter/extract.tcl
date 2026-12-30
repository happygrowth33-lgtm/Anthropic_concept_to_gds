read_db /work/6_final.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_flash_end" || [llength [$b getInsts]]!=358799 || ![design_is_routed]} {error "wrong database"}
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef /work/6_final.spef
puts "RETURN_EXTRACTED"
