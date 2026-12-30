read_db /tmp/metal/6_final.odb
set block [ord::get_db_block]
if {[$block getName] ne "npu_rd_lane" || [llength [$block getInsts]]!=142467} {error "unexpected design"}
write_abstract_lef -bloat_occupied_layers /work/npu_rd_lane.lef
puts "ABSTRACT_OK [llength [$block getBTerms]]"
