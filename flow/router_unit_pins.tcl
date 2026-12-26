# Logits and settings from above, bias loading at the left beside u_bias, token lists out below.
set ::env(PINS) /tmp/router_unit_pins.txt
set f [open $::env(PINS) w]
puts $f "top    M5  20.0 180.0 l_valid l_ready l_data l_last cfg_*"
puts $f "top    M7 190.0 210.0 rst_n clk"
puts $f "left   M6  20.0 200.0 bw_en bw_addr bw_data"
puts $f "bottom M5  20.0 220.0 t_valid t_ready t_expert t_none t_row t_token t_gate t_last t_more t_end"
close $f
source /proj/flow/pins_window.tcl
