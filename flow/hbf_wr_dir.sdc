# Small memories answer after 251 ps, about 100 um away.
set_input_delay [expr {0.40 * $clk_period}] -clock io [get_ports {cl_rdata[*] tm_rdata[*]}]
# al_valid -> hbf_wr_ans -> al_ready and ivo_valid -> hbf_wr_in -> ivo_done go out and come back in the same cycle.
set_output_delay [expr {0.55 * $clk_period}] -clock io [get_ports {al_valid ivo_valid}]
set_input_delay  [expr {0.45 * $clk_period}] -clock io [get_ports {al_ready ivo_done}]
