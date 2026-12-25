source /proj/flow/npu_joint.sdc
joint_in  500 {ul_d_i* dl_d_i* um_i* dm_i* xw_*_i*}
joint_out 500 {ul_d_o* dl_d_o* um_o* dm_o* xw_*_o*}
joint_in  280 {ul_v_i* dl_v_i}
joint_out 280 {ul_v_o* dl_v_o}
# The tile ticks 150 ps after us (npu_spine): it gives its addresses 200 ps after its tick and wants the words 350 ps after it. They must not change
# before it has taken the old ones: 150 ps, 15 of hold, 10 to spare.
set_input_delay  [expr {0.35 * $clk_period}] -clock io [get_ports {x_re* x_raddr*}]
set_output_delay [expr {0.50 * $clk_period}] -clock io [get_ports {x_rdata*}]
set_output_delay -min [expr {-175 * [joint_k]}] -clock io [get_ports {x_rdata*}]
set_false_path -from [get_ports {grp*}]
source /proj/flow/npu_cores.sdc
