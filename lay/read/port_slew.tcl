# How slow are the edges at the output pins of the core (load 30 fF), and does repair_design put repeaters in front of them once the ports have a limit?
set ::env(NOLAT) 1; source /read/paths_head.tcl
set t0 [clock seconds]; proc mark {s} { puts "SLEW [expr {[clock seconds] - $::t0}] s: $s"; flush stdout }
source /proj/flow/long_wires_rc.tcl; set_load 30 [all_outputs]; set_input_transition 60 [all_inputs -no_clocks]; estimate_parasitics -placement
proc slews {} {
  set v {}; foreach p [all_outputs] { set s 0; foreach k {slew_max_rise slew_max_fall} { set x [get_property $p $k]; if {[string is double -strict $x] && $x > $s} { set s $x } }; lappend v [list $s [get_full_name $p]] }
  set v [lsort -real -decreasing -index 0 $v]; foreach lim {100 150 200 320 600} { set n($lim) 0; foreach e $v { if {[lindex $e 0] > $lim} { incr n($lim) } } }
  mark "[llength $v] outputs, slower than 100 150 200 320 600 ps: $n(100) $n(150) $n(200) $n(320) $n(600); slowest [lrange $v 0 5]"
}
slews; source /flow/port_buffers.tcl; port_edges; port_buffers; estimate_parasitics -placement; mark "buffers at the pins"
repair_design -verbose -slew_margin 25 -cap_margin 10; estimate_parasitics -placement; slews; port_edges
exit
