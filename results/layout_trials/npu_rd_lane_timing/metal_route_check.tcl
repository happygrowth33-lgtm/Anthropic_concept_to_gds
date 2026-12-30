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
if {[info exists ::env(ROUTE_STAGE)] && $::env(ROUTE_STAGE) eq "prefill"} {
  # OpenROAD detailed routing precedes 5_3_fillcell. Reproduce that set of instances in RAM.
  set fillers {}
  foreach inst [$b getInsts] {
    if {![[$inst getMaster] isFiller]} {continue}
    foreach pin [$inst getITerms] {
      set net [$pin getNet]
      if {$net ne "NULL" && [$net getSigType] ni {POWER GROUND}} {error "non-supply filler pin"}
    }
    lappend fillers $inst
  }
  if {[llength $fillers] != 92087} {error "unexpected filler count [llength $fillers]"}
  foreach i $fillers {odb::dbInst_destroy $i}
  set cells [llength [$b getInsts]]
  if {$cells != 50380 || ![design_is_routed]} {error "pre-fill route state inconsistent"}
  puts "PREFILL_ONLY removed=[llength $fillers] cells=$cells"
}
puts "M7_CHECK_START"
drt::check_drc -output_file /work/route.drc
if {![file isfile /work/route.drc]} {error "missing output report"}
puts "M7_CHECK_FINISHED bytes=[file size /work/route.drc]"
