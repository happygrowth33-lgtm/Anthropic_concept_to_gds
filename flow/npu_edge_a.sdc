# strip: the register of the next segment stands 400 um behind the edge
set_input_delay  [expr {0.58 * $clk_period}] -clock io [get_ports {f_v* f_d* um_i*}]
set_output_delay [expr {0.58 * $clk_period}] -clock io [get_ports {xw_*_o* fc_o* f_pop}]
# tile: registers at its edge on both sides
set_output_delay [expr {0.45 * $clk_period}] -clock io [get_ports {w_data* w_valid sg_valid_o sg_o*}]
set_input_delay  [expr {0.45 * $clk_period}] -clock io [get_ports {y_data* y_valid y_side*}]
# npu_mid_core: words out of the memories pass it on their way, commands come out of its registers
set_output_delay [expr {0.50 * $clk_period}] -clock io [get_ports {i_data* r_data* r_side*}]
set_output_delay [expr {0.75 * $clk_period}] -clock io [get_ports {i_valid a_room r_valid y_room sg_ready_o um_o*}]
set_input_delay  [expr {0.45 * $clk_period}] -clock io [get_ports {i_go a_put r_ready}]
set_input_delay  [expr {0.35 * $clk_period}] -clock io [get_ports {sg_valid_i sg_i* fc_i* xw_*_i*}]
