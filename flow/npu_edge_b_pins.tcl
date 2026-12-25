source /proj/flow/npu_edge_pins.tcl
set ::env(PINS) /tmp/npu_edge_b_pins.txt
set f [open $::env(PINS) w]
strip_windows $f bottom
foreach p {0 1 2 3} v {hd_v {} {} {}} x {12.8 70.7 132.9 190.8} {
  set a [expr {0.6 + 60.6 * $p}]
  puts $f "bottom M7 $a [expr {$a + 60.4}] $v hd_d{4}@$p"
  puts $f "top    M7 $a [expr {$a + 60.4}] i_data{4}@$p"
  puts $f "bottom M5 $x [expr {$x + 39.7}] [expr {$p ? {} : {hw_v_o}}] hw_d{4}@$p"
}
puts $f "bottom M5  52.7  63.1 pd_d pd_v so_credit cr_i"
puts $f "bottom M5  63.2  70.5 so_o\[0:95\]"
puts $f "bottom M5 172.8 190.6 so_o\[96:145\] rq_o hr_o"
puts $f "top    M5 120.0 251.8 cfg_gd rd_valid rd_ready rd pr_valid pr_ready pr_addr rq_i hr_i cr_o hw_v_i hw_load wb_pop hd_v_o $mid_common"
puts $f "top    M5 252.6 641.0 r_data"
puts $f "left   M6 110.0 120.0 rst_n ev_tile clk"
close $f
source /proj/flow/pins_window.tcl
tile_pins bottom
