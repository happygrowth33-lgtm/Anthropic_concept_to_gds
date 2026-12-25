# Top left: the same windows as those of a group (attn_group_pins.tcl), so that the turn to the first group is like all others.
# Bottom: words of the memory port, each quarter below its memories. Right: operands above, everything else beside the memories.
set ::env(PINS) /tmp/attn_head_pins.txt
set f [open $::env(PINS) w]
puts $f "top M5 51.2 141.4 w v b"
puts $f "top M7   1.0  50.6 ld_data\[0:255\]"
puts $f "top M7 142.0 191.6 ld_data\[256:511\]"
puts $f "top M5   3.6  50.4 ld_v ld_bank ld_row ld_addr da_v da dr_v dr_bank dr_row dr_addr num cfg_c_o cfg_k_o"
puts $f "top M5 150.0 180.0 g_v\[0\] g_y{2}@0"
puts $f "top M5 200.0 230.0 g_v\[1\] g_y{2}@1"
for {set q 0} {$q < 4} {incr q} { set a [expr {4.0 + 69.12 * $q}]; puts $f "bottom M5 $a [expr {$a + 67}] kd_data{4}@$q" }
puts $f "bottom M7 120.0 160.0 kd_valid kd_tag"
puts $f "right M6 112.0 172.0 x_data"
puts $f "right M4 114.0 126.0 x_valid x_ready x_bank x_row x_addr x_busy cfg_c cfg_k beat"
puts $f "right M6  12.0 108.0 job_* blk_* kr_* o_* p_valid p_ready p_data y_*"
puts $f "left  M6 108.0 114.0 rst_n clk"
close $f
source /proj/flow/pins_window.tcl
# The beats stand where the rows of a group have theirs (attn_bus_x.txt: <port> <um>, made by lay/npu/attn_joints.py from the layout of fp8_row_core)
source /proj/flow/pins.tcl
set f [open /proj/flow/attn_bus_x.txt]
foreach l [split [read $f] "\n"] { if {[llength $l] == 2 && [string index $l 0] ne "#"} { put [lindex $l 0] M5 [lindex $l 1] $::top } }
close $f
