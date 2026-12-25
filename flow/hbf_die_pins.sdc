# The clock comes from the macro above with its data (clk) and leaves with ours (clk_o). Agreement at every edge between two
# macros, and with the strip at the uppermost one, in ps after the edge of the clock that crosses there:
#   down (data for the core dies, requests)   from the strip 50 .. 500 after the rising edge, from the macro above
#        250 .. 450 after the falling one; what we send ourselves 300 .. 450, so 50 ps are left between two macros
#   commands 50 .. 650, reset 50 .. 500 (both sent 100 or later), their registers stand at the upper edge      up (data and state of the core dies) 100 .. 350
# The earliest times were agreed at TT; $early (constraint.sdc) moves them on both sides of an edge as FF does.
if {![info exists early]} { set early 1.0 }
create_generated_clock -name clk_o -source [get_ports clk] -divide_by 1 [get_ports clk_o]
set down_i [get_ports {u_ni* u_nd*}]; set down_o [get_ports {d_ni* d_nd*}]; set cmd_i [get_ports {u_nc_valid u_nc[*] rst_n}]; set cmd_o [get_ports {d_nc_valid d_nc[*] rst_n_o}]
set up_i   [get_ports {d_nq* d_np* d_nr* d_nc_ready}]; set up_o [get_ports {u_nq* u_np* u_nr* u_nc_ready}]
unset_output_delay -clock io [all_outputs]
unset_input_delay  -clock io [all_inputs -no_clocks]
set_input_delay  -clock clk   -max 500 $down_i
set_input_delay  -clock clk   -min [expr {50 * $early}] $down_i
set_input_delay  -clock clk   -max 650 $cmd_i
set_input_delay  -clock clk   -min [expr {50 * $early}] $cmd_i
set_input_delay  -clock clk   -max 500 [get_ports rst_n]
set_input_delay  -clock clk   -clock_fall -add_delay -max 450 $down_i
set_input_delay  -clock clk   -clock_fall -add_delay -min [expr {250 * $early}] $down_i
set_output_delay -clock clk_o -clock_fall -max [expr {$clk_period - 450}] $down_o
set_output_delay -clock clk_o -clock_fall -min [expr {-300 * $early}] $down_o
set_output_delay -clock clk_o -max [expr {$clk_period - 650}] $cmd_o
set_output_delay -clock clk_o -min [expr {-100 * $early}] $cmd_o
set_output_delay -clock clk_o -max [expr {$clk_period - 500}] [get_ports rst_n_o]
set_input_delay  -clock clk_o -max 350 $up_i
set_input_delay  -clock clk_o -min [expr {100 * $early}] $up_i
set_output_delay -clock clk   -max [expr {$clk_period - 350}] $up_o
set_output_delay -clock clk   -min [expr {-100 * $early}] $up_o
# until the trees are built: the clock needs 0.2 ns from edge to edge and 0.2 ns in a tree
set_clock_latency 300 [get_clocks clk]
set_clock_latency 200 [get_clocks clk_o]
