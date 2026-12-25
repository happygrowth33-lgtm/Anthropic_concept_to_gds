# Second clock: 200 MHz, the most the always-on registers are made for. The ports of that side belong to it.
create_clock -name ref -period 5000 [get_ports refclk]
unset_input_delay -clock io [get_ports {refclk por_n part_n lr* on nr[*] d_ack d_a*}]
unset_output_delay -clock io [get_ports {rst_ref_n lc_ref* d_valid d_q*}]
set_input_delay  1000 -clock ref [get_ports {part_n lr[*] on nr[*] d_ack d_a*}]
set_output_delay 1000 -clock ref [get_ports {rst_ref_n lc_ref* d_valid d_q*}]
set_false_path -from [get_ports por_n]
source /proj/flow/sync_rules.tcl
sync_rules clk ref
if {[llength [info commands say]]} { set_propagated_clock [get_clocks ref] }        ;# called by signoff.tcl: both trees are real there
