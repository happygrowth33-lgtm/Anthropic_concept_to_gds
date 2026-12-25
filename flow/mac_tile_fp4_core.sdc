# The memory of the activations needs a good third of the cycle to answer; the rest is for the
# way through four lanes.
set_input_delay [expr {0.35 * $clk_period}] -clock io [get_ports {x_rdata[*]}]
# After a reset nothing arrives for eight cycles: the registers may leave it up to three cycles apart.
set_multicycle_path -setup 4 -from [get_ports rst_n]
set_multicycle_path -hold 3 -from [get_ports rst_n]
