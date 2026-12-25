# chain of the registers: one register per strip, in the middle, 320 um from either edge
set_input_delay  [expr {0.42 * $clk_period}] -clock io [get_ports {cs_v_i cs_i* ca_v_i ca_i* irq_i}]
set_output_delay [expr {0.60 * $clk_period}] -clock io [get_ports {cs_v_o cs_o* ca_v_o ca_o* irq_o}]
source /proj/flow/npu_cores.sdc
