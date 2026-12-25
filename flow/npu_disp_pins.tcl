# Right: opposite the pins of npu_mid_core at its left edge. Below: the activation store. Above: settings, layers, choices.
set ::env(PINS) /tmp/npu_disp_pins.txt
set f [open $::env(PINS) w]
puts $f "right  M4   2.0  31.0 cm_v cm_op cm_d"
puts $f "right  M6   4.0  66.0 dn_v dn_row dn_addr dn_data"
puts $f "right  M6  70.2 131.0 up_v up_q up_row up_addr up_data ev"
puts $f "bottom M5 102.0 175.0 as_valid as_addr ad_valid ad_data"
puts $f "top    M5 102.0 175.0 cfg_* ly_* c_* layer_done"
puts $f "top    M7 132.0 145.0 rst_n clk"
close $f
source /proj/flow/pins_window.tcl
