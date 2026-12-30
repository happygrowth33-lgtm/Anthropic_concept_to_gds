# Run OpenROAD's standalone detailed-route checker on the saved database in a fresh process.
read_db /tmp/stream/6_final.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_rd_lane" || [$b getDbUnitsPerMicron] != 1000} {error "wrong database"}
set area [$b getDieArea]
puts "AREA_DBU [$area xMin] [$area yMin] [$area xMax] [$area yMax]"
if {[$area xMax] != 158976 || [$area yMax] != 1021248} {error "unexpected dimensions"}
set count [llength [$b getInsts]]
if {$count != 142467} {error "expected the merged trial, found $count instances"}
puts "NPU_COMPONENTS $count"
foreach {name length} {net13768 2 {u_dp.r1\[298\]} 2} {
  set nn [$b findNet $name]
  if {$nn eq "NULL" || [$nn getWire] eq "NULL" || [llength [$nn getITerms]] != $length} {error "missing $name"}
}
set routed [design_is_routed -verbose]
puts "OPENDB_ROUTED $routed"
if {!$routed} {error "design is not fully routed"}
check_placement -verbose
puts "PLACEMENT_CHECKED"
set_routing_layers -signal M2-M7 -clock M2-M7
if {[catch {report_wire_length -detailed_route -summary} reason]} {puts "Length summary unavailable $reason"}
# The user-supplied stripe indices select the required box of the DRC,
# leaving the full grid, all 142,467 components, pins, shapes and special nets in place.
# TritonRoute 51b519df38 takes integer DBUs, clips markers that miss the
# requested box, and visits all overlapping FlexGC regions with the usual halo.
set height [$area yMax]
set width [$area xMax]
set total $::env(STRIPES)
if {$total<1 || $total>512} {error "bad stripe count"}
set seen {}
foreach id $::env(STRIPE_IDS) {
  if {$id<0 || $id>=$total || $id in $seen} {error "invalid stripe index $id"}
  lappend seen $id
  set lo [expr {($height*$id)/$total}]
  set hi [expr {($height*($id+1))/$total}]
  set bottom [expr {max(0,$lo-1200)}]
  set top [expr {min($height,$hi+1200)}]
  set region [list 0 $bottom $width $top]
  set rpt [format "/work/stripe%03d.drc" $id]
  if {[file exists $rpt]} {error "unexpected file $rpt"}
  puts "STRIPE_BEGIN $id $total core=$lo,$hi box=$region"
  flush stdout
  drt::check_drc -box $region -marker_name "stripe$id" -output_file $rpt
  if {![file isfile $rpt]} {error "missing stripe report $id"}
  puts "STRIPE_COMPLETE $id bytes=[file size $rpt]"
  flush stdout
}
if {[llength $seen]==0 || [llength [$b getInsts]]!=$count || ![design_is_routed]} {error "stripe run incomplete"}
puts "STRIPES_FINISHED [llength $seen]"
