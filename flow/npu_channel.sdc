# npu_channel: external budgets from npu_flash_end.sdc (PHY and sideband CSR chain) and npu_strip.sdc (engine chain, HBM/store).
set_input_delay  650 -clock io [get_ports r_pl_*]
set_output_delay 650 -clock io [get_ports r_lp_*]
set_input_delay  [expr {0.42 * $clk_period}] -clock io [get_ports {cs_v_i cs_i* ca_v_i ca_i* irq_i}]
set_output_delay [expr {0.60 * $clk_period}] -clock io [get_ports {cs_v_o cs_o* ca_v_o ca_o* irq_o}]
set_output_delay 0 -clock io [get_ports phy_rst_n]
set_false_path -to [get_ports phy_rst_n]
set_input_delay  [expr {0.42 * $clk_period}] -clock io [get_ports {dn_*_i* cm_*_i* up_*_i* ev_i* cfg_i*}]
set_output_delay [expr {0.60 * $clk_period}] -clock io [get_ports {dn_*_o* cm_*_o* up_*_o* ev_o* cfg_o*}]
set_false_path -from [get_ports {ch_i* last_i}]
set_false_path -to   [get_ports {ch_o* last_o}]
source /proj/flow/npu_cores.sdc
