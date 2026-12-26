# JTAG has a clock of its own; levels from other clocks come in through two registers (ctl_sync), straps never change.
create_clock -name tck -period 20000 [get_ports tck]
set_clock_groups -asynchronous -group [get_clocks {clk io}] -group [get_clocks tck]
set_false_path -from [get_ports {rst_n trst_n test_en strap* tms tdi uart_rx irq_i* st_ready* st_cattrip* st_temp*}]
set_false_path -to   [get_ports {tdo tdo_oe}]
