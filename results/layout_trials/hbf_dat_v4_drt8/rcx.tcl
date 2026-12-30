read_db /tmp/test.odb
set b [ord::get_db_block]
if {[$b getName] ne "hbf_dat" || [llength [$b getInsts]]!=100181 || [llength [$b getNets]]!=94825 || ![design_is_routed]} {error "wrong database"}
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef /work/measured.spef
puts "RCX_DONE"
