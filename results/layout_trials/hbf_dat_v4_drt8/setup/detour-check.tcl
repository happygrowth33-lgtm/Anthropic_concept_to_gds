read_db /tmp/input/layout.odb
set block [ord::get_db_block]
if {[$block getName] ne "hbf_dat" || [llength [$block getInsts]]!=100181 || [llength [$block getNets]]!=94825 || ![design_is_routed]} {error "wrong input"}
if {[$block getDbUnitsPerMicron]!=1000} {error "wrong DBU"}
set_routing_layers -signal M2-M7 -clock M4-M7
set region {98000 91000 105000 279000}
puts "BOX_DBU $region"
drt::check_drc -box $region -output_file /work/markers.rpt
puts "DRC_END"
