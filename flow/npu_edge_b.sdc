# strip: the register of the next segment stands 400 um behind the edge
set_input_delay  [expr {0.58 * $clk_period}] -clock io [get_ports {hd_v hd_d* pd_v pd_d* cr_i* so_credit}]
set_output_delay [expr {0.58 * $clk_period}] -clock io [get_ports {xw_*_o* hw_d* hr_o* rq_o* so_o*}]
# tile: registers at its edge on both sides
set_output_delay [expr {0.45 * $clk_period}] -clock io [get_ports {w_data* w_valid sg_valid_o sg_o*}]
set_input_delay  [expr {0.45 * $clk_period}] -clock io [get_ports {y_data* y_valid y_side*}]
# npu_mid_core: the words from flash come out of the memories of npu_edge_a and pass it on their way, commands come out of its registers
set_input_delay  [expr {0.67 * $clk_period}] -clock io [get_ports {i_data*}]
set_input_delay  [expr {0.55 * $clk_period}] -clock io [get_ports {hw_load}]
set_input_delay  [expr {0.45 * $clk_period}] -clock io [get_ports {r_ready pr_ready}]
set_input_delay  [expr {0.35 * $clk_period}] -clock io [get_ports {sg_valid_i sg_i* hr_i* rq_i* xw_*_i* rd rd_valid cfg_gd*}]
set_output_delay [expr {0.50 * $clk_period}] -clock io [get_ports {r_data* r_side*}]
set_output_delay [expr {0.70 * $clk_period}] -clock io [get_ports {r_valid y_room sg_ready_o wb_pop hd_v_o cr_o* rd_ready pr_valid pr_addr*}]
# only a wire between the middle and the next segment: 230 um here
set_input_delay  [expr {0.20 * $clk_period}] -clock io [get_ports {hw_v_i}]
set_output_delay [expr {0.50 * $clk_period}] -clock io [get_ports {hw_v_o}]
