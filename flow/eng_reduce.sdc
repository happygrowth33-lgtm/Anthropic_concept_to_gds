# the words come from a RAM: 251 ps from its clock (assumed) and the way through a gap
set_input_delay [expr {0.36 * $clk_period}] -clock io [get_ports {b_data*}]
