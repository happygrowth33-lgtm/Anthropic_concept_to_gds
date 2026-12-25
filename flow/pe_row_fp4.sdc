# Activations come out of a memory and cross up to three lanes before they arrive here; they may
# take 15 % of the cycle to cross this one.
set_input_delay  [expr {0.65 * $clk_period}] -clock io [get_ports {x_i[*] sx_i[*]}]
set_output_delay [expr {0.20 * $clk_period}] -clock io [get_ports {x_o[*] sx_o[*]}]
