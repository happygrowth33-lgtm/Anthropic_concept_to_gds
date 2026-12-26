# Both clocks at the same period, the harder case. What crosses stands still while its toggle runs through two registers (rtl/soc/reg_cdc.sv).
create_clock -name b_clk -period $clk_period [get_ports b_clk]
set_clock_groups -asynchronous -group [get_clocks {clk io}] -group [get_clocks b_clk]
