# Use the same OpenRCX model and extraction corner as ORFS final_outputs.tcl.
read_db /work/results/asap7/attn_tile/base/6_final.odb
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef /tmp/tile/base.spef
puts "TILE_RCX ORIGINAL"
