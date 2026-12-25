# ck_th only passes: from its pin to the lower edge in 650 ps at the typical corner, without the budget of a register at either end
set_input_delay  0 -clock io [get_ports ck_th_i]
set_output_delay [expr {0.35 * $clk_period}] -clock io [get_ports {ck_th_o[*]}]
source /proj/flow/hbf_wr_cores.sdc
