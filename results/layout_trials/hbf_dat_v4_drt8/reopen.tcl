read_db /tmp/original/5_2_route.odb
set block [ord::get_db_block]
if {[$block getName] ne "hbf_dat"} {error "wrong block"}
puts "REOPENED [$block getName] [llength [$block getInsts]] [llength [$block getNets]] [llength [$block getBTerms]] [$block getDbUnitsPerMicron]"
puts "ROUTED [design_is_routed]"
help detailed_route
help detailed_route_debug
help detailed_route_step
help check_drc
help write_guides
write_def /work/original.def
write_verilog /work/original.v
write_guides /work/original.guide
puts "EXPORTED"
