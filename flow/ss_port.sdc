# ss_port alone: one link (flow/soc_links.tcl)
source /proj/flow/soc_links.tcl
soc_link_in  0 [get_ports li_clk] [get_ports {li_v li_cr li_d[*]}]
soc_link_out 0 [get_ports lo_clk] [get_ports {lo_v lo_cr lo_d[*]}]
soc_crossings {0}
