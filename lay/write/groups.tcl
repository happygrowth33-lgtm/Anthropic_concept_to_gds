# Which groups of paths are slow with the wires of global routing and FACT times their capacitance: from, to (names without numbers), how many ends, worst slack;
# then the worst path of each of the first SHOW groups with places. WIRE: nets to show with their guides
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]; set f $::env(FACT)
foreach {l r c} {M2 2.97127E-02 1.74942E-01 M3 3.12870E-02 1.55554E-01 M4 1.80365E-02 1.78475E-01 M5 1.89935E-02 1.64264E-01 M6 1.18796E-02 1.87426E-01 M7 1.25096E-02 1.62979E-01} {
  set_layer_rc -layer $l -resistance $r -capacitance [expr {$c * $f}]
}
if {$::env(STAGE) eq "5_1_grt.odb"} { estimate_parasitics -global_routing } else { estimate_parasitics -placement }
proc short {p} { set n [string map {\\ {}} [get_full_name $p]]; return [regsub -all {\d+} [regsub {/[^/]*$} [regsub {\$_[A-Z_0-9]+$} [regsub {/[^/]*$} $n ""] ""] ""] "#"] }
array set n {}; array set w {}; array set best {}; set order {}
foreach p [find_timing_paths -path_delay max -group_path_count 20000 -endpoint_path_count 1 -slack_max $::env(LIM)] {
  set a [short [get_property $p startpoint]]; set b [short [get_property $p endpoint]]; set k "$a -> $b"; set s [get_property $p slack]
  if {![info exists n($k)]} { set n($k) 0; set w($k) $s; set best($k) $p; lappend order $k }
  incr n($k); if {$s < $w($k)} { set w($k) $s; set best($k) $p }
}
set list {}; foreach k $order { lappend list [list $w($k) $n($k) $k] }
set list [lsort -real -index 0 $list]; puts "RESULT factor $f: [llength $list] groups below $::env(LIM) ps"
foreach l [lrange $list 0 59] { puts "RESULT [format {%8.1f %5d  %s} {*}$l]" }
foreach l [lrange $list 0 [expr {$::env(SHOW) - 1}]] {
  set p $best([lindex $l 2]); puts "RESULT path [get_property $p slack] [get_full_name [get_property $p startpoint]] -> [get_full_name [get_property $p endpoint]]"
  set last ""
  foreach pt [get_property $p points] {
    set pin [get_property $pt pin]; set i [regsub {/[^/]*$} [get_full_name $pin] ""]; if {$i eq $last} continue; set last $i
    set inst [$block findInst $i]; if {$inst eq "NULL"} { puts "RESULT      [format %7.1f [get_property $pt arrival]] $i"; continue }
    set b [$inst getBBox]; puts "RESULT      [format %7.1f [get_property $pt arrival]] [format {%6.1f %6.1f} [expr {[$b xMin]/double($u)}] [expr {[$b yMin]/double($u)}]] $i [[$inst getMaster] getName]"
  }
}
exit
