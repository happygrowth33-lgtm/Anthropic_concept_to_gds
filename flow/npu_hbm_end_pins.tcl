# Top: opposite the lowest segment of tile B. Bottom and right: the port to HBM, words straight below those at the top; between them its commands and
# the wires of the copies (chan_port, which stands below: fw_*, cu_*, cs).
source /proj/flow/npu_edge_pins.tcl
set ::env(PINS) /tmp/npu_hbm_end_pins.txt
set f [open $::env(PINS) w]
strip_joint $f top {{ul_v[0] hd_d{4}@0} {ul_v[1] hd_d{4}@1} {ul_v[2] hd_d{4}@2} {ul_v[3] hd_d{4}@3}} {} \
  {{hw_v hw_d[0:511]} hw_d[512:1023] hw_d[1024:1535] hw_d[1536:2047]} um {dm[0:95]} {dm[96:327]}
for {set p 0} {$p < 4} {incr p} { set a [expr {0.6 + 60.6 * $p}]; puts $f "bottom M7 $a [expr {$a + 60.0}] hd_data{4}@$p" }
puts $f "bottom M5   5.8  58.0 hw_data{4}@0"
puts $f "bottom M5  58.5 110.5 hw_data{4}@1"
puts $f "bottom M5 111.0 131.0 hd_valid hw_valid hw_ready hw_addr hr_valid hr_ready hr_addr fw_valid fw_ready cu_ready cu_k cu_d cs"
puts $f "bottom M5 131.5 183.5 hw_data{4}@2"
puts $f "bottom M5 184.0 236.0 hw_data{4}@3"
puts $f "right  M4   2.0  62.8 pd_valid pd_data o_valid o_ready o_token o_index o_last o_data"
puts $f "right  M6   2.0  62.8 pw_valid pw_ready pw_addr pw_data pr_valid pr_ready pr_addr"
# toward npu_spine on M4: a block stands at a multiple of 0.432 um in the strip, which is one of M4's pitch but not of M6's
puts $f "left   M4  30.0  40.0 rst_n clk"
close $f
source /proj/flow/pins_window.tcl
joints_place
