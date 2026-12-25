# One way in full in a database with a clock tree: DB=<path without .odb>, TO=<end pin>|... or FROM=<input port>|..., MODE=min|max, CORNER
set corner $::env(CORNER); set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_$corner.lib }
foreach f [glob /rams/*_$corner.lib] { read_liberty $f }
read_db $::env(DB).odb; read_sdc $::env(DB).sdc; source /flow/long_wires_rc.tcl; estimate_parasitics -placement; set_propagated_clock [get_clocks clk]
if {[info exists ::env(FROM)]} { set_input_delay 0 -clock clk [all_inputs -no_clocks]; foreach t [split $::env(FROM) "|"] { report_checks -from [get_ports $t] -path_delay $::env(MODE) -format full_clock_expanded -fields {slew cap net fanout} -digits 1 }; exit }
foreach t [split $::env(TO) "|"] { report_checks -to [expr {[string first / $t] < 0 ? [get_ports $t] : [get_pins $t]}] -path_delay $::env(MODE) -format full_clock_expanded -fields {slew cap net fanout} -digits 1 }
exit
