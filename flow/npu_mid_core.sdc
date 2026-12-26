# chain: one register per strip, in the middle, 320 um from either edge
set_input_delay  [expr {0.42 * $clk_period}] -clock io [get_ports {dn_*_i* cm_*_i* up_*_i* ev_i* cfg_i*}]
set_output_delay [expr {0.60 * $clk_period}] -clock io [get_ports {dn_*_o* cm_*_o* up_*_o* ev_o* cfg_o*}]
# npu_edge_a, npu_edge_b: what comes out of registers there, what comes out of memories
set_input_delay  [expr {0.32 * $clk_period}] -clock io [get_ports {fc_credit* cs_i* cu_k_i* cu_d_i* i_valid a_room sg_ready* y_room* r_valid* wb_pop hd_v credit* rd_ready pr_valid pr_addr*}]
set_input_delay  [expr {0.52 * $clk_period}] -clock io [get_ports {r_data* r_side* by_i*}]
set_input_delay  [expr {0.32 * $clk_period}] -clock io [get_ports {r_side[14] r_side[29]}]      ;# the kind of a row decides who takes it
# memories and enables wait for these in the same cycle
set_output_delay [expr {0.57 * $clk_period}] -clock io [get_ports {i_go a_put r_ready* pr_ready hw_v}]
set_output_delay [expr {0.47 * $clk_period}] -clock io [get_ports {hw_load}]
set_output_delay [expr {0.67 * $clk_period}] -clock io [get_ports {sg_valid* sg* s32* fc* cs_o* cu_k_o* cu_d_o* hw_c hr* rq* xw_* rd[*] rd_valid cfg_gd*}]
set_output_delay [expr {0.31 * $clk_period}] -clock io [get_ports {by_o*}]
# number of the strip, end of the chain: stand still long before the reset ends
set_false_path -from [get_ports {ch_i* last_i}]
set_false_path -to   [get_ports {ch_o* last_o}]
source /proj/flow/npu_cores.sdc
