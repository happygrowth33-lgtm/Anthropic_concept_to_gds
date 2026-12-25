# strip: the register of the next segment stands 370 um behind the edge
set_input_delay  [expr {0.45 * $clk_period}] -clock io [get_ports {hw_v hw_d* dm*}]
set_output_delay [expr {0.45 * $clk_period}] -clock io [get_ports {ul_v* hd_d* um*}]
source /proj/flow/npu_cores.sdc
