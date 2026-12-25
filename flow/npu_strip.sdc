# npu_strip: the joint with the flash end as between two segments, the chain of the strips as in npu_mid_core.sdc, HBM and store as everywhere (20 %)
set_input_delay  [expr {0.45 * $clk_period}] -clock io [get_ports {ul_*_i* um_i*}]
set_output_delay [expr {0.45 * $clk_period}] -clock io [get_ports {dl_*_o* dm_o*}]
set_input_delay  [expr {0.42 * $clk_period}] -clock io [get_ports {dn_*_i* cm_*_i* up_*_i* ev_i* cfg_i*}]
set_output_delay [expr {0.60 * $clk_period}] -clock io [get_ports {dn_*_o* cm_*_o* up_*_o* ev_o* cfg_o*}]
set_false_path -from [get_ports {ch_i* last_i}]
set_false_path -to   [get_ports {ch_o* last_o clk_f rst_f_n}]
source /proj/flow/npu_cores.sdc
