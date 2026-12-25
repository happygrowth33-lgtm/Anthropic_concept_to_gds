# Before every detailed placement: cells that the tools have put over a macro meanwhile (repeaters, buffers of the clock tree and for hold) go to the
# nearest free room (room_again.tcl), all others stay. The rows may be nearly full now: ROOM_LATER, default 0.95,0.92,0.8 (tap cells take the rest).
# PRE_GLOBAL_ROUTE_TCL of <block>.mk, and part of its PRE_CTS_TCL.
if {![llength [info commands room_less_placement]]} {
  rename detailed_placement_helper room_less_placement
  proc detailed_placement_helper {args} {
    set ::env(ROOM_AGAIN) [expr {[info exists ::env(ROOM_LATER)] ? $::env(ROOM_LATER) : "0.95,0.92,0.8"}]
    uplevel #0 {source /proj/flow/room_again.tcl}; room_less_placement {*}$args
  }
}
