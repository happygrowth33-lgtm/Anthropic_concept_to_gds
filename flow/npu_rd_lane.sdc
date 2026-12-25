# At the bottom a band of 86 um follows, in which the wires move sideways by up to 420 um to the next register.
set_output_delay [expr {0.45 * $clk_period}] -clock io [get_ports {l_v l_d* cm_credit b_v_o b_o* wr_free_o*}]
set_input_delay  [expr {0.35 * $clk_period}] -clock io [get_ports {cm_v cm_page* cm_groups* w_pop wr_v_i wr_i*}]
set_false_path -from [get_ports {lane_id*}]
source /proj/flow/npu_cores.sdc
