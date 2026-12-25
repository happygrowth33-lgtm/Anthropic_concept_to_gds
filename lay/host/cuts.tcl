# What a cut through a finished block would cost: signal wires that cross the vertical lines CUTS (um), i.e. pins on each side of the cut, and
# the wires inside. Needs only the database.   ODB, CUTS
read_db $::env(ODB)
set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]
foreach c $::env(CUTS) { set over($c) 0; set clocks($c) 0 }
set n 0; set pins 0; set pass 0; set long 0; set hp 0.0
foreach net [$block getNets] {
  if {[$net getSigType] in {POWER GROUND}} { continue }
  set x0 1e18; set x1 -1e18; set y0 1e18; set y1 -1e18; set b 0
  foreach t [$net getITerms] { set r [$t getBBox]; set x0 [expr {min($x0,[$r xMin])}]; set x1 [expr {max($x1,[$r xMax])}]; set y0 [expr {min($y0,[$r yMin])}]; set y1 [expr {max($y1,[$r yMax])}] }
  foreach t [$net getBTerms] { set r [$t getBBox]; incr b; set x0 [expr {min($x0,[$r xMin])}]; set x1 [expr {max($x1,[$r xMax])}]; set y0 [expr {min($y0,[$r yMin])}]; set y1 [expr {max($y1,[$r yMax])}] }
  if {$x1 < $x0} { continue }
  incr n; incr pins $b; set l [expr {($x1 - $x0 + $y1 - $y0) / double($u)}]; set hp [expr {$hp + $l}]; if {$l > 100} { incr long }
  foreach c $::env(CUTS) { if {$x0 < $c * $u && $x1 > $c * $u} { if {[$net getSigType] eq "CLOCK"} { incr clocks($c) } else { incr over($c) } } }
}
puts "CUTS [$block getName]: $n wires, $pins pins, [format %.0f $hp] um between their ends, $long wires longer than 100 um"
foreach c $::env(CUTS) { puts "CUTS at x = $c um: $over($c) signals, $clocks($c) clock wires" }
