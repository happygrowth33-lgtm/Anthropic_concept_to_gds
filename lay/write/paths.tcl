# Which parts miss the clock: all endpoints with a negative slack on a stage, by start and end register group; and the worst path of the largest groups
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
if {[file exists /work/results/asap7/$::env(DESIGN_NAME)/base/6_final.spef] && $::env(STAGE) eq "6_final.odb"} { read_spef /work/results/asap7/$::env(DESIGN_NAME)/base/6_final.spef } else { estimate_parasitics -placement }
proc part {pin} {                                ;# instance without bit numbers and cell type
  set n [get_full_name $pin]; regsub {/[A-Z0-9a-z]+$} $n {} n; regsub {\$_.*$} $n {} n; regsub -all {\[[0-9]+\]} $n {} n; return $n
}
set lim [expr {[info exists ::env(LIM)] ? $::env(LIM) : 0}]
array set cnt {}; array set wst {}; set all 0
foreach p [find_timing_paths -path_delay max -group_path_count 4000 -endpoint_path_count 1 -slack_max $lim] {
  set s [get_property $p slack]; set k "[part [get_property $p startpoint]] -> [part [get_property $p endpoint]]"
  incr all; incr cnt($k); if {![info exists wst($k)] || $s < $wst($k)} { set wst($k) $s }
}
puts "RESULT endpoints below $lim ps: $all, groups [array size cnt]"
foreach k [lsort -command {apply {{a b} {expr {$::wst($a) < $::wst($b) ? -1 : 1}}}} [array names cnt]] { puts "RESULT [format %8.1f $wst($k)] n [format %4d $cnt($k)]  $k"; if {[incr shown] > 60} break }
exit
