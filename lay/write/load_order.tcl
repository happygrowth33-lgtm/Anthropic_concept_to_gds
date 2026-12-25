# Does a load that is set behind read_spef count, and what does a second reading do? NETS: outputs with one driver. The same net by hand: spef_net.py <run> <net> <fF>
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input 6_final.odb
set spef $::env(RESULTS_DIR)/6_final.spef
proc show {w} {
  foreach n $::env(NETS) {
    with_output_to_variable t { report_net -digits 3 $n }; set c {}; foreach l [split $t \n] { if {[regexp -nocase {capacitance} $l]} { lappend c [string trim $l] } }
    puts "ORDER $w | $n | edge [format %.1f [get_property [get_ports $n] slew_max]] ps | [join $c {, }]"
  }
}
if {$::env(LOAD) ne ""} { set_load $::env(LOAD) [all_outputs]; read_spef $spef; show "$::env(LOAD) fF first, wires read once"; exit }
set_load 0 [all_outputs]; read_spef $spef; show "0 fF first, wires read once"
set_load 30 [all_outputs]; show "30 fF set behind the reading"
read_spef $spef; show "30 fF, wires read a second time"
exit
