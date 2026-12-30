# Use the same OpenRCX model and extraction corner as ORFS final_outputs.tcl.
read_db /tmp/tile/repair.odb
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef /tmp/tile/repair.spef
puts "TILE_RCX REPAIRED"
