# Groups stand on top of each other: every bus enters at the top and leaves at the bottom at the same x, words on their way back the other way
# round. The beats run straight into the first row and out of the last one. Buses over the memories: loads on M7, the rest on M5.
set ::env(PINS) /tmp/attn_group_pins.txt
set f [open $::env(PINS) w]
foreach side {top bottom} d {i o} u {o i} {
  puts $f "$side M5 51.2 141.4 w_$d v_$d b_$d"
  puts $f "$side M7   1.0  50.6 ld_data_$d\[0:255\]"
  puts $f "$side M7 142.0 191.6 ld_data_$d\[256:511\]"
  puts $f "$side M5   3.6  50.4 ld_v_$d ld_bank_$d ld_row_$d ld_addr_$d da_v_$u da_$u dr_v_$d dr_bank_$d dr_row_$d dr_addr_$d num_$d cfg_c_$d cfg_k_$d"
  puts $f "$side M5 150.0 180.0 g_v_$u g_y_$u"
}
puts $f "left M4 275.4 276.0 rst_n clk"                  ;# close to the middle: nearly at the same height in a mirrored column, but not on the same place
close $f
source /proj/flow/pins_window.tcl
source /proj/flow/pins.tcl
if {[info exists ::env(MACROS)] && $::env(MACROS) ne ""} { foreach bterm [$::block getBTerms] {        ;# a trial of the pins has no macros
  set name [$bterm getName]
  if {[regexp {^[wvb]_([io])(\[|$)} $name -> d]} { put $name M5 [lindex [opposite $bterm] 0] [expr {$d eq "i" ? $::top : 0}] }
} }
