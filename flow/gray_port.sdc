# gray_port alone: like ss_port; the Gray pointers have to arrive within one cycle of each other
source /proj/flow/soc_links.tcl
soc_link_in  0 [get_ports li_clk] [get_ports {li_v li_cr li_d[*]}]
soc_link_out 0 [get_ports lo_clk] [get_ports {lo_v lo_cr lo_d[*]}]
soc_crossings {0}
set_max_delay 700 -ignore_clock_latency -from [get_clocks li_0] -to [get_pins -hierarchical {*meta*/D}]
