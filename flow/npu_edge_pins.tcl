# Common to npu_edge_a and npu_edge_b; $tile is the edge that faces the FP4 tile and its first segment of activations, $mid the other one,
# towards npu_mid_core. Wires along the strip keep the x they have in npu_act_seg_pins.tcl, weights and results of the tile stand
# exactly opposite its pins (npu_tile_x.txt).
proc strip_windows {f tile} {
  foreach {b x} {0 5.8 1 110.5 2 125.9 3 230.6} {
    puts $f "$tile M5 $x [expr {$x + 6.9}] xw_v_o\[$b\] xw_row_o{4}@$b xw_addr_o{4}@$b xw_data_o{4}@$b"
  }
  puts $f "$tile M5 238.2 244.6 sg_valid_o sg_ready_i sg_o w_valid w_ready y_valid y_side"
  puts $f "$tile M5 259.7 641.4 w_data y_data"
}
proc tile_pins {tile} {
  set f [open /proj/flow/npu_tile_x.txt]
  foreach line [split [read $f] "\n"] { if {[scan $line "%s %d %f" n i x] == 3} { pw_put "$n\[$i\]" $tile M5 $x } }
  close $f
}
# the middle: what both edges have, in the order of npu_mid_core
set mid_common {sg_valid_i sg_ready_o sg_i y_room r_valid r_ready r_side xw_v_i xw_row_i xw_addr_i xw_data_i}
