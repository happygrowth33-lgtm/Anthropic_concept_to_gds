# The slowest ways of hbf_rd_core at a stage of the layout (STAGE = 3_place, 4_cts, 6_final ...), grouped by where they start and end:
# which way needs a register. Wires estimated from the placement (or, with ROUTED=1, from global routing kept in the database).
# Run by paths.sh. CORNER TT by default.
source /read/paths_head.tcl
puts "WNS setup [format %.1f [worst_slack -max]] hold [format %.1f [worst_slack -min]] TNS setup [format %.0f [total_negative_slack -max]] hold [format %.0f [total_negative_slack -min]]"
# a name without its numbers and without what the tools have added to it
proc kind {p} {
  set n [get_full_name $p]
  regsub -all {\\} $n {} n; regsub {/[A-Za-z]+$} $n {} n
  regsub {\$_DFF.*$} $n {} n; regsub {_reg.*$} $n {} n; regsub -all {\[\d+\]} $n {[]} n; regsub -all {\d+} $n {#} n
  return $n
}
array set cnt {}; array set worst {}; array set at {}
foreach p [find_timing_paths -path_delay max -group_path_count 20000 -endpoint_path_count 1 -slack_max [expr {[info exists ::env(BELOW)] ? $::env(BELOW) : 0}]] {
  set k "[kind [get_property $p startpoint]] -> [kind [get_property $p endpoint]]"; set s [get_property $p slack]
  if {![info exists cnt($k)]} { set cnt($k) 0; set worst($k) 1e9 }
  incr cnt($k); if {$s < $worst($k)} { set worst($k) $s; set at($k) "[get_full_name [get_property $p startpoint]] -> [get_full_name [get_property $p endpoint]]" }
}
set rows {}; foreach k [array names cnt] { lappend rows [list $worst($k) $cnt($k) $k $at($k)] }
puts "[llength $rows] kinds of ways below the limit"
foreach r [lrange [lsort -real -index 0 $rows] 0 [expr {[info exists ::env(ROWS)] ? $::env(ROWS) : 44}]] { puts [format "%8.1f ps %5d  %s" [lindex $r 0] [lindex $r 1] [lindex $r 2]] }
if {[info exists ::env(FULL)]} { report_checks -path_delay max -fields {slew cap net fanout} -digits 1 -group_path_count $::env(FULL) }
exit
