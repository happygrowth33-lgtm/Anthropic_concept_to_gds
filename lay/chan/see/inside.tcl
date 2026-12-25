# The way behind (or in front of) a pin of a core inside this core: PINS, typical, wires estimated from its placement after the clock tree
set b $::env(BLOCK); set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach f [concat [glob -nocomplain /macros/*/views/*_TT.lib] [glob -nocomplain /rams/*_TT.lib]] { read_liberty $f }
read_db /in/results/asap7/$b/base/4_1_cts.odb; source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
create_clock -name clk -period 1000 [get_ports clk]; set_propagated_clock [get_clocks clk]; estimate_parasitics -placement
set_input_delay 0 -clock clk [delete_from_list [all_inputs] [get_ports clk]]; set_output_delay 0 -clock clk [all_outputs]
foreach p $::env(PINS) {
  puts "== $p"
  if {[get_property [get_ports $p] direction] eq "input"} { report_checks -from [get_ports $p] -fields {slew cap fanout} -digits 0 -unique_paths_to_endpoint -group_path_count 1 } else { report_checks -to [get_ports $p] -fields {slew cap fanout} -digits 0 }
}
exit
