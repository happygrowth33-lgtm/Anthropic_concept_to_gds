read_db /tmp/input/layout.odb
set block [ord::get_db_block]
if {[$block getName] ne "hbf_dat" || [llength [$block getInsts]]!=100181 || [llength [$block getNets]]!=94825 || ![design_is_routed]} {error "wrong input"}
set_routing_layers -signal M2-M7 -clock M4-M7
set die [$block getDieArea]
if {[$block getDbUnitsPerMicron] != 1000 || [$die xMin] != 0 || [$die yMin] != 0 || [$die xMax] != 209952 || [$die yMax] != 803520} {error "unexpected die"}
set i $::env(SLICE)
set total $::env(COUNT)
if {$i<0 || $i>=$total || $total<1} {error "bad slice"}
if {$total%4 != 0} {error "four columns required"}
set nx 4
set ny [expr {$total/4}]
set c [expr {$i%4}]
set r [expr {$i/4}]
set x0 [expr {max(0,(209952*$c)/$nx-1000)}]
set x1 [expr {min(209952,(209952*($c+1))/$nx+1000)}]
set y0 [expr {max(0,(803520*$r)/$ny-1000)}]
set y1 [expr {min(803520,(803520*($r+1))/$ny+1000)}]
set box [list $x0 $y0 $x1 $y1]
puts "BOX_DBU $box"
drt::check_drc -box $box -output_file /work/markers.rpt
puts "DRC_END"
