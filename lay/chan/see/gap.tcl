read_db /in/$::env(DB); set block [ord::get_db_block]
array unset n; set k 0
foreach r [$block getRows] { set b [$r getBBox]; set x0 [expr {[$b xMin]/1000.0}]; set x1 [expr {[$b xMax]/1000.0}]; set y [expr {[$b yMin]/1000.0}]
  if {$x1 > 425 && $x0 < 440 && $y > 1000 && $y < 2035} { incr n([format "%.2f..%.2f" $x0 $x1]); lappend ys([format "%.2f..%.2f" $x0 $x1]) $y } }
foreach r [array names n] { puts "rows $r: $n($r), y [lindex $ys($r) 0] .. [lindex $ys($r) end]" }
foreach i [$block getInsts] { set b [$i getBBox]; set x [expr {([$b xMin]+[$b xMax])/2000.0}]; set y [expr {([$b yMin]+[$b yMax])/2000.0}]
  if {![$i isBlock] && $x > 430.9 && $x < 433.0 && $y > 1790 && $y < 2028} { incr c([[$i getMaster] getName]) } }
foreach m [array names c] { puts "cells in the gap: $m $c($m)" }
foreach m {BUFx8_ASAP7_75t_R BUFx12f_ASAP7_75t_R BUFx16f_ASAP7_75t_R BUFx24_ASAP7_75t_R BUFx4f_ASAP7_75t_R} { puts "$m [expr {[[[ord::get_db] findMaster $m] getWidth]/1000.0}]" }
# nets whose macro pins face each other over this gap but at different heights
foreach net [$block getNets] {
  if {[$net getSigType] in {POWER GROUND}} { continue }
  set a {}; foreach t [$net getITerms] { set i [$t getInst]; if {![$i isBlock]} { continue }; set b [$t getBBox]; set x [expr {[$b xMin]/1000.0}]; if {$x > 430.0 && $x < 434} { lappend a [list [expr {[$b yMin]/1000.0}] [$i getName]/[[$t getMTerm] getName]] } }
  if {[llength $a] < 2} { continue }
  set a [lsort -real -index 0 $a]; set d [expr {[lindex $a end 0] - [lindex $a 0 0]}]; if {$d > 60} { puts [format "%.0f um: %s" $d $a] }
}
exit
