# attn_tile: network side as in attn_head.sdc (its budgets are those of the head)
set_input_delay  [expr {0.40 * $clk_period}] -clock io [get_ports {kd_* x_valid x_bank x_row* x_addr* x_data* p_valid* p_data*}]
set_false_path -from [get_ports {cfg_*}]
source /proj/flow/npu_cores.sdc
