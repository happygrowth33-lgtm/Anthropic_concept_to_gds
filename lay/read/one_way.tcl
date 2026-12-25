# The slowest way into each of some registers with the places of its cells: where does the time go? TO = names (glob) of the ends, "|" between them.
set ::env(ROWS) 0
source /read/paths_head.tcl
set block [ord::get_db_block]
foreach to [split $::env(TO) "|"] {
  foreach p [find_timing_paths -path_delay max -to [get_pins $to] -group_path_count 1 -endpoint_path_count 1] {
    puts "== slack [format %.1f [get_property $p slack]]"; set last {}; set t0 0
    foreach pt [get_property $p points] {
      set pin [get_property $pt pin]; set n [get_full_name $pin]; set t [get_property $pt arrival]; set i [$block findInst [regsub {/[^/]+$} $n {}]]; if {$i eq "NULL"} { set i [$block findInst [string map {[ {\[} ] {\]}} [regsub {/[^/]+$} $n {}]]] }
      if {$i eq "NULL"} { puts [format "%7.1f %6.1f  %s" $t [expr {$t - $t0}] $n]; set t0 $t; continue }
      set b [$i getBBox]; set x [expr {([$b xMin] + [$b xMax]) / 2000.0}]; set y [expr {([$b yMin] + [$b yMax]) / 2000.0}]
      set d [expr {$last eq {} ? 0 : abs($x - [lindex $last 0]) + abs($y - [lindex $last 1])}]; set last [list $x $y]
      puts [format "%7.1f %6.1f %6.1f um  (%6.1f %7.1f) %-14s %s" $t [expr {$t - $t0}] $d $x $y [string map {_ASAP7_75t_R {}} [[$i getMaster] getName]] $n]; set t0 $t
    }
  }
}
exit
