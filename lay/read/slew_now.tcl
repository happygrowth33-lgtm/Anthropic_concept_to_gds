# Edges at the output pins of the core as the database is now (30 fF at every pin), nothing changed: run like port_slew.sh, DB=<path without .odb>
set corner TT; set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach f [concat [glob /macros/*/views/*_TT.lib] [glob /rams/*_TT.lib]] { read_liberty $f }
read_db $::env(DB).odb; read_sdc $::env(DB).sdc; source /flow/long_wires_rc.tcl; set_load 30 [all_outputs]; set_input_transition 60 [all_inputs -no_clocks]; estimate_parasitics -placement; set_propagated_clock [get_clocks clk]
set v {}; foreach p [all_outputs] { set s 0; foreach k {slew_max_rise slew_max_fall} { set x [get_property $p $k]; if {[string is double -strict $x] && $x > $s} { set s $x } }; lappend v [list $s [get_full_name $p]] }
set v [lsort -real -decreasing -index 0 $v]; foreach lim {100 150 200 320} { set n($lim) 0; foreach e $v { if {[lindex $e 0] > $lim} { incr n($lim) } } }
puts "SLEW [llength $v] outputs, slower than 100 150 200 320 ps: $n(100) $n(150) $n(200) $n(320); slowest [lrange $v 0 3]"
puts "SLEW inside, over the limit of the library:"; report_check_types -max_slew -max_capacitance -violators; exit
