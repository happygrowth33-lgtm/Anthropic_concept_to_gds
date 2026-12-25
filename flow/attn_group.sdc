# The registers of the buses stand in the middle of a group, 277 um from the edge, and so do those of the next one.
set_input_delay  [expr {0.32 * $clk_period}] -clock io [get_ports {ld_*_i* dr_*_i* da_v_i da_i* g_*_i*}]
set_output_delay [expr {0.32 * $clk_period}] -clock io [get_ports {ld_*_o* dr_*_o* da_v_o da_o* g_*_o*}]
set_false_path -from [get_ports {first* hold* cfg_*}]
source /proj/flow/npu_cores.sdc
