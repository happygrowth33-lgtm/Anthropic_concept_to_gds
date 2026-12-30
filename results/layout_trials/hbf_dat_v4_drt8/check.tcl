read_db /tmp/input/layout.odb
set block [ord::get_db_block]
if {[$block getName] ne "hbf_dat" || [llength [$block getInsts]]!=100181 || [llength [$block getNets]]!=94825 || ![design_is_routed]} {error "wrong input"}
set_routing_layers -signal M2-M7 -clock M4-M7
if {[info exists ::env(WHOLE)]} {
    drt::check_drc -output_file /work/markers.rpt
} else {
    set region {103 166 114 235}
    if {[info exists ::env(DB_COORDS)]} {set region {103000 166000 114000 235000}}
    puts "REGION $region"
    drt::check_drc -box $region -output_file /work/markers.rpt
}
puts "DRC_END"
