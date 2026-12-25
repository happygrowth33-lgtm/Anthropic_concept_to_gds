# To the first group and back: the edge of a group, see attn_group.sdc
set_input_delay  650 -clock io [get_ports {da_v da[*] g_v* g_y*}]
set_output_delay [expr {$::env(CLK_PS) - 330}] -clock io [get_ports {v b[*] w[*] ld_v ld_bank ld_row* ld_addr* ld_data* dr_*}]
set_false_path -from [get_ports {cfg_*}]
set_false_path -to   [get_ports {num* cfg_*_o*}]
# Network side: words come out of memories or queues of the ports
set_input_delay  [expr {0.40 * $clk_period}] -clock io [get_ports {kd_* x_valid x_bank x_row* x_addr* x_data* p_valid* p_data*}]
source /proj/flow/npu_cores.sdc
