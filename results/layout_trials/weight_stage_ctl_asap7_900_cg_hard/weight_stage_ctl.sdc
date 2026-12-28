# settings: they change only between two layers, when nothing is under way
set_multicycle_path -setup 3 -from [get_ports {cfg_*}]
set_multicycle_path -hold  2 -from [get_ports {cfg_*}]
# Reserve time in npu_mid_core for the path from pt_ready to pt_valid.
set_output_delay [expr {0.92 * $clk_period}] -clock io [get_ports pt_ready]
set_input_delay [expr {0.49 * $clk_period}] -clock io [get_ports pt_valid]
