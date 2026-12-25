# Reference clock: 100 MHz in the specification, 200 MHz at most in the registers; the run uses the period of the queue.
# What comes from a channel has made the way of the clock and its own, up to 5 mm each, and arrives at any time of the period: its levels
# end in synchronisers, its data stand still before a level has passed them. So no hold; the limit of 2 ns only keeps the ways in here
# short. What goes there leaves with the falling edge; the clock goes along.
set_input_delay  -max [expr {$clk_period - 2000}] -clock io [get_ports {l_rsp* r_rsp*}]
set_false_path   -hold -from [get_ports {l_rsp* r_rsp*}]
set_output_delay -max 1000 -clock io [get_ports {l_cmd* r_cmd* l_all* r_all*}]
set_output_delay -min 0 -clock io [get_ports {l_cmd* r_cmd* l_all* r_all*}]
set_false_path -to [get_ports {l_all[42] r_all[42]}]
# The neighbour touches us: every output drives the wire inside it up to its first cell, up to 28 fF (die/look/edge_load.py).
set_load 30 [all_outputs]
