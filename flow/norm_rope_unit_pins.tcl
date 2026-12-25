# Numbers from above, results below, loading of gains and frequencies at the left, beside their memory
set ::env(PINS) /tmp/norm_rope_unit_pins.txt
set f [open $::env(PINS) w]
puts $f "top    M5 150.0 225.0 x_* cmd_* cfg_exp_i"
puts $f "top    M7 180.0 190.0 rst_n clk"
puts $f "bottom M5 150.0 225.0 y8_* y4_*"
puts $f "left   M6  20.0 220.0 gw_* fw_*"
close $f
source /proj/flow/pins_window.tcl
