read_db /work/6_final.odb
set blk [ord::get_db_block]
if {[$blk getName] ne "npu_rd_lane" || [llength [$blk getInsts]]!=142467 || ![design_is_routed]} {error "unexpected M7 layout"}
check_placement -verbose
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef 6_final.spef
puts "METAL_EXTRACTED"
