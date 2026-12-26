# Opposite the pins of npu_edge_a (top) and npu_edge_b (bottom), the same windows and the same order; the chain at the left and at the right
# at the same heights, so that strips side by side join by straight wires.
set ::env(PINS) /tmp/npu_mid_core_pins.txt
set f [open $::env(PINS) w]
foreach side {top bottom} by {by_i by_o} t {0 1} {
  for {set p 0} {$p < 4} {incr p} { set a [expr {0.6 + 60.6 * $p}]; puts $f "$side M7 $a [expr {$a + 60.4}] $by{4}@$p" }
  puts $f "$side M5 252.6 641.0 r_data{2}@$t"
  set common($t) "sg_valid\[$t\] sg_ready\[$t\] sg{2}@$t s32\[$t\] y_room\[$t\] r_valid\[$t\] r_ready\[$t\] r_side{2}@$t xw_v{2}@$t xw_row{2}@$t xw_addr{2}@$t xw_data{2}@$t"
}
puts $f "top    M5 180.0 251.8 fc fc_credit cs_i cu_k_o cu_d_o i_valid i_go a_put a_room $common(0)"
puts $f "bottom M5 120.0 251.8 cfg_gd rd_valid rd_ready rd pr_valid pr_ready pr_addr rq hr credit hw_v hw_c hw_load wb_pop hd_v cu_k_i cu_d_i cs_o $common(1)"
foreach side {left right} in {i o} out {o i} own {{ch_i last_o} {ch_o last_i}} {
  puts $f "$side M4  2.0  31.0 cfg_$in cm_v_$in cm_op_$in cm_d_$in"
  puts $f "$side M6  4.0  66.0 dn_v_$in dn_row_$in dn_addr_$in dn_data_$in"
  puts $f "$side M6 66.2 68.2 $own"
  puts $f "$side M6 70.2 131.0 up_v_$out up_q_$out up_row_$out up_addr_$out up_data_$out ev_$out"
}
# toward npu_spine on M4: a block stands at a multiple of 0.432 um in the strip, which is one of M4's pitch but not of M6's
puts $f "left M4 68.6 70.0 rst_n clk"
close $f
set ::pw_grid 1                                                 ;# places of straps that stop above a memory or a block count, too (npu_edge_pins.tcl)
source /proj/flow/pins_window.tcl
