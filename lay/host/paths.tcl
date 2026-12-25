# the worst ways between registers after the clock tree, wires estimated, TT
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach f [glob -nocomplain /rams/*_TT.lib] { read_liberty $f }
read_db $::env(ODB); read_sdc $::env(SDC); set_propagated_clock [get_clocks clk]
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl; set_load 30 [all_outputs]; if {![string match *1_synth* $::env(ODB)]} { estimate_parasitics -placement } else { unset_propagated_clock [get_clocks clk] }
foreach p [find_timing_paths -path_delay max -from [all_registers -clock_pins] -to [all_registers -data_pins] -group_path_count 400 -endpoint_path_count 1] {
  puts "E [format %.1f [get_property $p slack]] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]" }
report_checks -path_delay max -from [all_registers -clock_pins] -to [all_registers -data_pins] -format full_clock_expanded -fields {slew cap fanout} -digits 1
