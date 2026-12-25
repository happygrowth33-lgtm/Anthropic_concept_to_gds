# Reference clock: 100 MHz in the specification, 200 MHz at most in the registers; the run uses the period of the queue.
# What comes from a channel has made the way of the clock and its own, up to 5 mm each: it may arrive late in the period, never
# earlier than the way of the nearest one. What goes there leaves with the falling edge; the clock goes along.
set_input_delay  -max [expr {$clk_period - 2000}] -clock io [get_ports {l_rsp* r_rsp*}]
set_input_delay  -min 200 -clock io [get_ports {l_rsp* r_rsp*}]
set_output_delay -max 1000 -clock io [get_ports {l_cmd* r_cmd* l_all* r_all*}]
set_output_delay -min 0 -clock io [get_ports {l_cmd* r_cmd* l_all* r_all*}]
set_false_path -to [get_ports {l_all[42] r_all[42]}]
