# PHY side on the left (M4 data, M6 read data and commands), NPU ring and port K on the right, cfg/stat and clock on top.
set ::env(PINS) /tmp/hbm_ctrl_ram_pins.txt
set f [open $::env(PINS) w]
puts $f "left   M4   6.0 555.0 ph_wd"
puts $f "left   M6   6.0 555.0 ph_rd ph_rd_v ph_wd_v ph_nck ph_col_* ph_row_*"
puts $f "right  M4   6.0 555.0 hw_data hd_data hw_valid hw_ready hw_addr hr_valid hr_ready hr_addr hd_valid"
puts $f "right  M6   6.0 555.0 kd_data kr_valid kr_ready kr_addr kr_tag kd_valid kd_last kd_tag"
puts $f "top    M5  20.0 160.0 cfg"
puts $f "top    M7 170.0 180.0 rst_n clk"
puts $f "top    M5 190.0 325.0 stat"
close $f
source /proj/flow/pins_window.tcl
