# The clock tree of hbf_link_dev (enables of the copied clock gates buffered), and free room for the new cells before they are placed.
source /proj/flow/room_dpl.tcl
source /proj/flow/hbf_link_dev_pre_cts.tcl
# tree_split wants a buffer in the middle of its loads; at the left edge of the core that was 0.2 um beside the die, and insert_buffer gives up there
if {![llength [info commands room_insert_buffer]]} {
  rename insert_buffer room_insert_buffer
  proc insert_buffer {args} {
    set k [lsearch -exact $args -location]
    if {$k >= 0} {
      set b [[ord::get_db_block] getCoreArea]; set u [[ord::get_db_block] getDbUnitsPerMicron]; lassign [lindex $args $k+1] x y
      set x [expr {min(max($x, double([$b xMin]) / $u), double([$b xMax]) / $u - 1.2)}]; set y [expr {min(max($y, double([$b yMin]) / $u), double([$b yMax]) / $u - 0.3)}]
      lset args $k+1 [list $x $y]
    }
    room_insert_buffer {*}$args
  }
}
