# The clock comes from the macro above with its data (clk) and leaves with ours (clk_o). Agreement at every edge between two
# macros, and with the strip at the uppermost one, in ps after the edge of the clock that crosses there:
#   down (data for the core dies, requests)   50 .. 500      commands 50 .. 650, their registers stand at the upper edge
#   up   (data and state of the core dies)   100 .. 350
create_generated_clock -name clk_o -source [get_ports clk] -divide_by 1 [get_ports clk_o]
set down_i [get_ports {u_ni* u_nd* rst_n}]; set down_o [get_ports {d_ni* d_nd* rst_n_o}]
set up_i   [get_ports {d_nq* d_np* d_nr* d_nc_ready}]; set up_o [get_ports {u_nq* u_np* u_nr* u_nc_ready}]
unset_output_delay -clock io [all_outputs]
unset_input_delay  -clock io [all_inputs -no_clocks]
set_input_delay  -clock clk   -max 500 $down_i
set_input_delay  -clock clk   -min  50 $down_i
set_input_delay  -clock clk   -max 650 [get_ports {u_nc_valid u_nc[*]}]
set_input_delay  -clock clk   -min  50 [get_ports {u_nc_valid u_nc[*]}]
set_output_delay -clock clk_o -max [expr {$clk_period - 500}] $down_o
set_output_delay -clock clk_o -min -50 $down_o
set_output_delay -clock clk_o -max [expr {$clk_period - 650}] [get_ports {d_nc_valid d_nc[*]}]
set_output_delay -clock clk_o -min -50 [get_ports {d_nc_valid d_nc[*]}]
set_input_delay  -clock clk_o -max 350 $up_i
set_input_delay  -clock clk_o -min 100 $up_i
set_output_delay -clock clk   -max [expr {$clk_period - 350}] $up_o
set_output_delay -clock clk   -min -100 $up_o
# until the trees are built: the clock needs 0.2 ns from edge to edge and 0.2 ns in a tree
set_clock_latency 300 [get_clocks clk]
set_clock_latency 200 [get_clocks clk_o]
