# The clock comes from the macro above with its data (clk) and leaves with ours (clk_o). Agreement at every edge between two
# macros, and with the strip at the uppermost one, in ps after the edge of the clock that crosses there:
#   down (data for the core dies, requests)   from the strip -50 .. 400 after the rising edge, from the macro above
#        275 .. 450 after the falling one; what we send ourselves 295 .. 450, so 20 ps are left between two macros
#   commands 50 .. 650, reset 50 .. 500 (both sent 100 or later), their registers stand at the upper edge
#   up (state of the core dies) needed at 350, sent 250 .. 310, data needed at 400, sent 300 .. 380
#   the valid of data goes to clock gates, and these see the clock before the registers do
#        u_ni_valid, u_nd_valid from the strip up to 450, nq_valid sent 240 .. 280, needed at 330; nc_ready goes through gates at both
#        ends: sent 270 .. 340, needed at 380
# Measured on the first finished layout with extracted wires (26 December): from the strip up to 406 to 414, up data needed at 401 to 406, sent 330 .. 377.
# The earliest times were agreed at TT; $early (constraint.sdc) moves them on both sides of an edge as FF does. Between two of these macros SS moves them as
# well ($pair): the neighbour is the same macro on the same die (measured 1.42).
if {![info exists early]} { set early 1.0 }
set pair [expr {[info exists ::env(CORNER)] && $::env(CORNER) eq "SS" ? 1.36 : $early}]
create_generated_clock -name clk_o -source [get_ports clk] -divide_by 1 [get_ports clk_o]
set down_i [get_ports {u_ni* u_nd*}]; set down_o [get_ports {d_ni* d_nd*}]; set cmd_i [get_ports {u_nc_valid u_nc[*] rst_n}]; set cmd_o [get_ports {d_nc_valid d_nc[*] rst_n_o}]
set up_i   [get_ports {d_nq* d_np* d_nr* d_nc_ready}]; set up_o [get_ports {u_nq* u_np* u_nr* u_nc_ready}]
unset_output_delay -clock io [all_outputs]
unset_input_delay  -clock io [all_inputs -no_clocks]
set_input_delay  -clock clk   -max 400 $down_i
set_input_delay  -clock clk   -min -50 $down_i
set_input_delay  -clock clk   -max 650 $cmd_i
set_input_delay  -clock clk   -min [expr {50 * $early}] $cmd_i
set_input_delay  -clock clk   -max 500 [get_ports rst_n]
set_input_delay  -clock clk   -max 450 [get_ports {u_ni_valid u_nd_valid}]
set_input_delay  -clock clk   -clock_fall -add_delay -max 450 $down_i
set_input_delay  -clock clk   -clock_fall -add_delay -min [expr {275 * $pair}] $down_i
set_output_delay -clock clk_o -clock_fall -max [expr {$clk_period - 450}] $down_o
set_output_delay -clock clk_o -clock_fall -min [expr {-295 * $pair}] $down_o
set_output_delay -clock clk_o -max [expr {$clk_period - 650}] $cmd_o
set_output_delay -clock clk_o -min [expr {-100 * $early}] $cmd_o
set_output_delay -clock clk_o -max [expr {$clk_period - 500}] [get_ports rst_n_o]
set_input_delay  -clock clk_o -max 350 $up_i
set_input_delay  -clock clk_o -min [expr {100 * $early}] $up_i
set_output_delay -clock clk   -max [expr {$clk_period - 310}] $up_o
set_output_delay -clock clk   -min [expr {-250 * $early}] $up_o
foreach {ports_i first sent needed} {nq_data* 300 380 400 nq_valid 240 280 330 nc_ready 270 340 380} {
  set_input_delay  -clock clk_o -max $needed [get_ports d_$ports_i]
  set_output_delay -clock clk   -max [expr {$clk_period - $sent}] [get_ports u_$ports_i]
  set_output_delay -clock clk   -min [expr {-$first * $early}] [get_ports u_$ports_i]
}
# The neighbour touches us, nobody can put a repeater between: every output has to drive the wire inside the neighbour up to its first
# cell, up to 28 fF (look/edge_load.py), and our inputs see the slope that results.
set_load 30 [all_outputs]
set_input_transition 60 [all_inputs -no_clocks]
# until the trees are built: the clock needs 0.2 ns from edge to edge and 0.2 ns in a tree
set_clock_latency 300 [get_clocks clk]
set_clock_latency 200 [get_clocks clk_o]
# None of our pins has a neighbour that ticks with us (the clock takes 0.3 ns through every macro): the budgets above count there, not the fifth of the
# period that signoff.tcl leaves the neighbour of every other block
set own_pins [concat $down_i $down_o $cmd_i $cmd_o $up_i $up_o]
