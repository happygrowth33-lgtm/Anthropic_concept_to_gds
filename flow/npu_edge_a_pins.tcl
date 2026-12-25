source /proj/flow/npu_edge_pins.tcl
set ::env(PINS) /tmp/npu_edge_a_pins.txt
set f [open $::env(PINS) w]
strip_windows $f top
for {set p 0} {$p < 4} {incr p} {
  set a [expr {0.6 + 60.6 * $p}]
  puts $f "top    M7 $a [expr {$a + 60.4}] f_v\[$p\] f_d{4}@$p"
  puts $f "bottom M7 $a [expr {$a + 60.4}] i_data{4}@$p"
}
puts $f "top    M5  52.6  54.0 um_i"
puts $f "top    M5  63.2  66.5 fc_o f_pop"
puts $f "bottom M5 180.0 251.8 fc_i um_o\[8:11\] i_valid i_go a_put a_room $mid_common"
puts $f "bottom M5 252.6 641.0 r_data"
puts $f "left   M6  60.0  70.0 rst_n um_o\[0:7\] ev_tile clk"
close $f
source /proj/flow/pins_window.tcl
tile_pins top
