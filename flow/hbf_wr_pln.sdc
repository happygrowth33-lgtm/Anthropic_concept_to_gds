# The memory of the jobs answers after 251 ps, up to 100 um away.
set_input_delay [expr {0.40 * $clk_period}] -clock io [get_ports {in_rdata[*]}]
# ld_valid -> hbf_wr_ld -> ld_ready and the same for ec_* go out and come back in the same cycle.
set_output_delay [expr {0.55 * $clk_period}] -clock io [get_ports {ld_valid ec_valid ld_plane[*] ec_plane[*]}]
set_input_delay  [expr {0.45 * $clk_period}] -clock io [get_ports {ld_ready ec_ready}]
