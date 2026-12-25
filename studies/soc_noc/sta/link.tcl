set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
set libs [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib]
foreach f $libs { read_liberty $f }
read_liberty /w/out/noc_ss_tx.lib
read_liberty /w/out/noc_ss_rx.lib
read_lef $plat/lef/asap7_tech_1x_201209.lef
read_lef $plat/lef/asap7sc7p5t_28_R_1x_220121a.lef
read_lef /w/blocks.lef
read_verilog /w/link_top.v
link_design link_top
create_clock -name clk -period 1000 [get_ports ck]
set_propagated_clock [get_clocks clk]
set_input_delay 200 -clock clk [all_inputs -no_clocks]
set_output_delay 200 -clock clk [all_outputs]
puts "---- without a generated clock: does the clock reach the receiver through the model?"
report_check_types -max_delay
set pe [find_timing_paths -to [get_pins u_rx/d_i[0]] -unconstrained]
puts "paths to u_rx/d_i\[0\]: [llength $pe]"
report_checks -to [get_pins u_rx/d_i[0]] -unconstrained -format end
puts "---- with it"
create_generated_clock -name fwd_ab -source [get_pins u_tx/clk] -divide_by 1 -invert [get_pins u_tx/clk_o]
set_propagated_clock [get_clocks fwd_ab]
report_checks -path_delay max -to [get_pins u_rx/d_i[3]] -format full_clock_expanded -digits 1
report_checks -path_delay min -to [get_pins u_rx/d_i[0]] -format full_clock_expanded -digits 1
puts "---- all 129 wires"
foreach m {max min} { set a {}; foreach p [find_timing_paths -path_delay $m -to [get_pins u_rx/d_i[*]] -group_path_count 1000 -endpoint_path_count 1] { lappend a [get_property $p slack] }; set a [lsort -real $a]; puts "$m paths [llength $a] worst slack [lindex $a 0] best [lindex $a end]" }
puts "---- receiver output against the receiver's own clock"
report_checks -path_delay max -to [get_ports d_o[0]] -format full_clock_expanded -digits 1
report_clock_skew
exit
