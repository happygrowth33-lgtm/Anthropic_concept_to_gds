# Nets that cross the line y = Y and stay left of X1 (or right of X0), counted by name; with the range of their ends. STAGE, Y, X0, X1
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]; set y [expr {$::env(Y) * $u}]
array unset n; set all 0
foreach net [$block getNets] {
  if {[$net getSigType] in {POWER GROUND}} continue
  set b [$net getTermBBox]
  if {[$b yMin] >= $y || [$b yMax] <= $y || [$b xMax] > $::env(X1) * $u || [$b xMin] < $::env(X0) * $u} continue
  set d [$net getFirstOutput]; set from [expr {$d eq "NULL" ? "pin" : [[[$d getInst] getMaster] getName]}]
  set to {}; foreach t [$net getITerms] { if {$t ne $d} { lappend to [[[$t getInst] getMaster] getName] } }; if {[llength [$net getBTerms]]} { lappend to pin }
  set k "[regsub -all {\[\d+\]|\d+$} [string map {\\ {}} [$net getName]] {}] : $from -> [lindex $to 0] x[expr {[llength $to] > 1 ? {n} : 1}]"
  if {![info exists n($k)]} { set n($k) [list 0 1e9 0 1e9 0] }
  lassign $n($k) c x0 x1 y0 y1; incr all
  set n($k) [list [expr {$c + 1}] [expr {min($x0, [$b xMin] / $u)}] [expr {max($x1, [$b xMax] / $u)}] [expr {min($y0, [$b yMin] / $u)}] [expr {max($y1, [$b yMax] / $u)}]]
}
set l {}; foreach k [array names n] { lappend l [concat [list $k] $n($k)] }
puts "RESULT nets across y $::env(Y) between x $::env(X0) and $::env(X1): $all"
foreach e [lrange [lsort -integer -decreasing -index 1 $l] 0 24] { puts "RESULT [format {%5d  x %4.0f %4.0f  y %4.0f %4.0f  %s} [lindex $e 1] [lindex $e 2] [lindex $e 3] [lindex $e 4] [lindex $e 5] [lindex $e 0]]" }
exit
