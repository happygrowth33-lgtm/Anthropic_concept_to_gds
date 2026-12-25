# Activations come out of a memory and cross the lanes in the same cycle.
set_input_delay [expr {0.40 * $clk_period}] -clock io [get_ports {x_i[*] sx_i[*]}]
