source /proj/flow/npu_edge_pins.tcl
set ::env(PINS) /tmp/npu_edge_a_pins.txt
set f [open $::env(PINS) w]
strip_joint $f top {{f_v[0] f_d{4}@0} {f_v[1] f_d{4}@1} {f_v[2] f_d{4}@2} {f_v[3] f_d{4}@3}} $xw_out {{dl_v_o dl_d_o[0:511]} dl_d_o[512:1023] dl_d_o[1024:1535] dl_d_o[1536:2047]} \
  um_i {dm_o[0:95]} {dm_o[96:327]}
tile_windows $f top
for {set p 0} {$p < 4} {incr p} { set a [expr {0.6 + 60.6 * $p}]; puts $f "bottom M7 $a [expr {$a + 60.4}] i_data{4}@$p" }
puts $f "bottom M5 180.0 251.8 fc_i um_o cu_k_i cu_d_i i_valid i_go a_put a_room $mid_common"
puts $f "bottom M5 252.6 641.0 r_data"
# toward npu_spine on M4: a block stands at a multiple of 0.432 um in the strip, which is one of M4's pitch but not of M6's
puts $f "left   M4  60.0  70.0 rst_n ev_tile clk"
close $f
source /proj/flow/pins_window.tcl
joints_place
tile_pins top
