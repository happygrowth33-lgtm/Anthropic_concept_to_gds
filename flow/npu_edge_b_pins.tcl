source /proj/flow/npu_edge_pins.tcl
set ::env(PINS) /tmp/npu_edge_b_pins.txt
set f [open $::env(PINS) w]
strip_joint $f bottom {{hd_v hd_d{4}@0} {^1 hd_d{4}@1} {^1 hd_d{4}@2} {^1 hd_d{4}@3}} $xw_out {{hw_v_o hw_d[0:511]} hw_d[512:1023] hw_d[1024:1535] hw_d[1536:2047]} \
  {pd_d pd_v so_credit cr_i cu_k_i} {dm_o[0:95]} {dm_o[96:327]}
tile_windows $f bottom
for {set p 0} {$p < 4} {incr p} { set a [expr {0.6 + 60.6 * $p}]; puts $f "top    M7 $a [expr {$a + 60.4}] i_data{4}@$p" }
puts $f "top    M5 120.0 251.8 cfg_gd rd_valid rd_ready rd pr_valid pr_ready pr_addr rq_i hr_i cr_o hw_v_i hw_c_i hw_load wb_pop hd_v_o cu_k_o cu_d_o cs_i $mid_common"
puts $f "top    M5 252.6 641.0 r_data"
# toward npu_spine on M4: a block stands at a multiple of 0.432 um in the strip, which is one of M4's pitch but not of M6's
puts $f "left   M4 110.1 120.1 rst_n ev_tile clk"               ;# ev_tile crosses the spine between two of its rows of cells
close $f
source /proj/flow/pins_window.tcl
joints_place
tile_pins bottom
