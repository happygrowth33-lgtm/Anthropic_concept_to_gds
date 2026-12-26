# Second clock: the reference clock, 200 MHz at most. dn leaves the middle of the die with its falling edge; up is a level for the other side.
create_clock -name ref -period 5000 [get_ports refclk]
unset_input_delay -clock io [get_ports {refclk aon_rst_n dn}]
unset_output_delay -clock io [get_ports up]
set_input_delay  3500 -clock ref [get_ports dn]
set_input_delay  1000 -clock ref [get_ports aon_rst_n]
set_output_delay 1000 -clock ref [get_ports up]
source /proj/flow/sync_rules.tcl
sync_rules clk ref
if {[llength [info commands say]]} { set_propagated_clock [get_clocks ref] }
