# To the first group: over the band in which the buses turn, 270 um to its registers or to the first row
set_output_delay [expr {0.40 * $clk_period}] -clock io [get_ports {ld_* dr_*}]
set_output_delay [expr {0.35 * $clk_period}] -clock io [get_ports {v b* w*}]
set_input_delay  [expr {0.60 * $clk_period}] -clock io [get_ports {da_v da* g_v* g_y*}]
# Network side: words come out of memories or queues of the ports
set_input_delay  [expr {0.40 * $clk_period}] -clock io [get_ports {kd_* x_valid x_bank x_row* x_addr* x_data* p_valid* p_data*}]
source /proj/flow/npu_cores.sdc
