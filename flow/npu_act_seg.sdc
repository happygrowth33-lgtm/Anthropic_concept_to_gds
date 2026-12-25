# Along the strip a wire goes from register to register over 744 um: 45 % of the cycle outside on either side.
# The tile gives its addresses 200 ps after its clock and wants the words 350 ps after it; its clock comes 150 ps after ours (level 3 sees to it).
set_input_delay  [expr {0.45 * $clk_period}] -clock io [get_ports {ul_?_i* dl_?_i* um_i* dm_i* xw_*_i*}]
set_output_delay [expr {0.45 * $clk_period}] -clock io [get_ports {ul_?_o* dl_?_o* um_o* dm_o* xw_*_o*}]
set_input_delay  [expr {0.35 * $clk_period}] -clock io [get_ports {x_re* x_raddr*}]
set_output_delay [expr {0.50 * $clk_period}] -clock io [get_ports {x_rdata*}]
set_false_path -from [get_ports {grp*}]
source /proj/flow/npu_cores.sdc
