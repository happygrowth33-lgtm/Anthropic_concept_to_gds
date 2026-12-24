# Period in ps (ASAP7 and GT2N liberty both use ps). 20% of the cycle at each pin.
current_design $::env(DESIGN_NAME)
set clk_period $::env(CLK_PS)
create_clock -name clk -period $clk_period [get_ports clk]
set data_in [all_inputs -no_clocks]
set_input_delay  [expr {0.2 * $clk_period}] -clock clk $data_in
set_output_delay [expr {0.2 * $clk_period}] -clock clk [all_outputs]
