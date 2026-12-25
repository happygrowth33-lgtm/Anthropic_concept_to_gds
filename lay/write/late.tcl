# Late ends of a stage in groups (names without index): number, worst slack, start of the worst. STAGE, LIM (ps, default 0), EST=0: without estimating the wires
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
if {![info exists ::env(EST)] || $::env(EST)} { estimate_parasitics -placement }
set lim [expr {[info exists ::env(LIM)] ? $::env(LIM) : 0}]
proc short {n} { return [regsub -all {\$_.*$|\[\d+\]} [string map {\\ {}} $n] {}] }
array unset g
foreach p [find_timing_paths -path_delay max -group_path_count 20000 -endpoint_path_count 1 -slack_max $lim] {
  set s [get_property $p slack]; set e [short [get_full_name [get_property $p endpoint]]]; set a [short [get_full_name [get_property $p startpoint]]]
  if {![info exists g($e)]} { set g($e) [list 0 $s $a] }
  lset g($e) 0 [expr {[lindex $g($e) 0] + 1}]
}
set list {}; foreach e [array names g] { lappend list [concat [list $e] $g($e)] }
set list [lsort -real -index 2 $list]
puts "RESULT groups of ends below $lim ps: [llength $list]"
foreach l [lrange $list 0 49] { puts "RESULT [format {%8.1f ps  n %4d  %-44s from %s} [lindex $l 2] [lindex $l 1] [lindex $l 0] [lindex $l 3]]" }
exit
