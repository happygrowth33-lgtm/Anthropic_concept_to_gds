# how far away the first cells behind the input pins stand
read_db $::env(ODB)
set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron].0
foreach port [$block getBTerms] {
  if {[$port getIoType] ne "INPUT" || [set net [$port getNet]] eq "NULL"} continue
  set b [[lindex [$port getBPins] 0] getBBox]; set x [expr {([$b xMin]+[$b xMax])/2}]; set y [expr {([$b yMin]+[$b yMax])/2}]; set far 0; set n 0
  foreach t [$net getITerms] { incr n; set d [[$t getInst] getBBox]; set w [expr {(abs(([$d xMin]+[$d xMax])/2-$x)+abs(([$d yMin]+[$d yMax])/2-$y))/$u}]; if {$w > $far} { set far $w; set m [[[$t getInst] getMaster] getName] } }
  if {$n} { puts "I [regsub {\[.*} [$port getName] {}] $m [format %.1f $far] $n" }
}
puts "PEAK [exec cat /sys/fs/cgroup/memory.peak]"
