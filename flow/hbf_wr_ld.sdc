# The data memory answers after 251 ps, up to 330 um away: 560 ps are gone when the data are at the pin.
set_input_delay [expr {0.62 * $clk_period}] -clock io [get_ports {dm_rdata[*]}]
