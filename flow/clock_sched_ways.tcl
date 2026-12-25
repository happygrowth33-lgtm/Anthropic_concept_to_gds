# Second process of clock_sched.tcl: how much time has every way between two branches of the clock left, with the tree as it stands? For one corner.
#   DIR/now.odb, now.sdc   the core with its clock tree;  DIR/branches.txt: "<branch> <clock pin> [gate]" for every register, macro and clock gate
#   -> DIR/ways_<corner>.max, .min: "<launching branch> <catching branch> <slack ps> <from> <to>";  DIR/times_<corner>.txt: "<branch> <mean> <first> <last>"
set d $::env(DIR); set corner $::env(CORNER); set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach f [concat [glob -nocomplain /macros/*/views/*_$corner.lib] [glob -nocomplain /rams/*_$corner.lib]] { read_liberty $f }
read_db $d/now.odb; read_sdc $d/now.sdc
if {[info exists ::env(WIRES)]} { source $::env(WIRES) }
estimate_parasitics -placement; set_propagated_clock [get_clocks $::env(CLOCK)]
set f [open $d/branches.txt]; while {[gets $f line] >= 0} { lassign $line b p gate; regsub {/[^/]*$} $p {} i; set of($i) $b; if {$gate eq ""} { lappend pins($b) $p } }; close $f
set f [open $d/times_$corner.txt w]
foreach b [lsort [array names pins]] {
  set ps [get_pins $pins($b)]; group_path -name $b -from $ps; set a {}
  foreach p $ps { set v [get_property $p arrival_max_rise]; if {[string is double -strict $v]} { lappend a $v } }
  if {[llength $a]} { set a [lsort -real $a]; puts $f "$b [format "%.1f %.1f %.1f" [expr ([join $a +]) / [llength $a]] [lindex $a 0] [lindex $a end]]" }
}
close $f
foreach p [all_inputs -no_clocks] { set of([string map {\\ {}} [get_full_name $p]]) PINS }; foreach p [all_outputs] { set of([string map {\\ {}} [get_full_name $p]]) PINS }
foreach {mode most} [expr {$corner eq "TT" ? {max 700 min 500} : {min 500}}] {
  if {$mode eq "min"} { set_false_path -from [all_inputs -no_clocks]; set_false_path -to [all_outputs] }       ;# hold at the pins is the business of the level above
  set f [open $d/ways_$corner.$mode w]; set k 0
  foreach p [find_timing_paths -path_delay $mode -group_path_count 80000 -endpoint_path_count 1 -slack_max $most] {
    set r {}; set n {}
    foreach x [list [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]] {
      set x [string map {\\ {} { } _} $x]; lappend n $x; if {![info exists of($x)]} { regsub {/[^/]*$} $x {} x }; lappend r [expr {[info exists of($x)] ? $of($x) : "?"}]
    }
    puts $f "$r [format %.1f [get_property $p slack]] $n"; incr k
  }
  close $f; puts "clock_sched: $corner $mode $k ways"
}
puts "clock_sched: $corner worst set-up [format %.1f [worst_slack -max]], hold [format %.1f [worst_slack -min]]"
exit
