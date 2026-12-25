# biases come out of a memory (251 ps, assumed) and over a gap; the settings stand still
set_input_delay [expr {0.36 * $clk_period}] -clock io [get_ports {b_rdata*}]
set_multicycle_path -setup 3 -from [get_ports {cfg_*}]
set_multicycle_path -hold  2 -from [get_ports {cfg_*}]
