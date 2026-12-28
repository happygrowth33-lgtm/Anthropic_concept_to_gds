# Before global routing of the two-branch 1 ns lane. Delay capture on
# the retry paths, then protect the six dr_slot inputs at the fast corner.
# The script deliberately fails if synthesis changes the target pins.
proc lane_delay {key pin master} {
  set p [get_pins -quiet $pin]
  if {[llength $p] != 1} { error "Need exactly one $pin" }
  set load [sta::sta_to_db_pin $p]
  set n [$load getNet]
  set flag [$n isDoNotTouch]
  if {$flag} { $n setDoNotTouch 0 }
  lassign [[$load getInst] getLocation] x y
  set inst [sta::sta_to_db_inst [insert_buffer -buffer_cell ${master}_ASAP7_75t_R -load_pins $p -buffer_name lane_delay_$key -net_name lane_tap_$key]]
  $inst setLocation $x $y
  $inst setPlacementStatus PLACED
  if {$flag} { $n setDoNotTouch 1 }
  if {[string match "*/CLK" $pin]} { [[$inst findITerm Y] getNet] setSigType CLOCK }
  puts "DELAY $key $master $pin at $x $y"
}
lane_delay page {u_ctl.iss_page[16]$_DFFE_PP_/CLK} HB4xp67
lane_delay slot {u_ctl.iss_slot[4]$_DFFE_PP_/CLK} HB2xp67
foreach bit {0 1 2 3 4 5} {
  lane_delay dr_slot_$bit [format {u_ctl.dr_slot[%d]$_DFFE_PN0P_/D} $bit] HB3xp67
}
global_connect
source /proj/flow/host_ports.tcl
source /proj/flow/strap_ends.tcl
puts "Lane M5 extensions: [strap_ends]"
if {[strap_ends 0]} {error "Lane strap still ends short of its enclosure"}
