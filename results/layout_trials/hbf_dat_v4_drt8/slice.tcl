read_db /tmp/input/layout.odb
set block [ord::get_db_block]
if {[$block getName] ne "hbf_dat" || [llength [$block getInsts]]!=100181 || [llength [$block getNets]]!=94825 || ![design_is_routed]} {error "wrong input"}
set_routing_layers -signal M2-M7 -clock M4-M7
set die [$block getDieArea]
if {[$block getDbUnitsPerMicron] != 1000 || [$die xMin] != 0 || [$die yMin] != 0 || [$die xMax] != 209952 || [$die yMax] != 803520} {error "unexpected die"}
set i $::env(SLICE)
set total $::env(COUNT)
if {$i<0 || $i>=$total || $total<1} {error "bad slice"}
set lo [expr {max(0,(803520*$i)/$total-2000)}]
set hi [expr {min(803520,(803520*($i+1))/$total+2000)}]
set box [list 0 $lo 209952 $hi]
puts "BOX_DBU $box"
drt::check_drc -box $box -output_file /work/markers.rpt
puts "DRC_END"
