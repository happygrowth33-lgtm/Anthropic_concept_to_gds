set scripts [file dirname [info script]]
source [file join $scripts reopen.tcl]
write_verilog -sort -include_pwr_gnd $::env(EDGE_DEST)/after.v
check_placement -verbose
puts "BUS_REOPENED"
