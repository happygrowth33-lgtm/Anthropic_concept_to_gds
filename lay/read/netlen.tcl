# HPWL by name group of the nets of a placed design (ODB in the environment)
read_db $::env(ODB)
set block [ord::get_db_block]
set u [expr {double([$block getDbUnitsPerMicron])}]
array set n {}; array set l {}; array set p {}
set tot 0
foreach net [$block getNets] {
  if {[$net getSigType] in {POWER GROUND}} continue
  set b [$net getTermBBox]
  set len [expr {([$b dx] + [$b dy]) / $u}]
  set k [regsub -all {\d+} [regsub {\\?\[.*} [$net getName] {}] "#"]
  set k [string range $k 0 33]
  if {![info exists n($k)]} { set n($k) 0; set l($k) 0.0; set p($k) 0 }
  incr n($k); set l($k) [expr {$l($k) + $len}]; incr p($k) [llength [$net getITerms]]
  set tot [expr {$tot + $len}]
}
puts "total mm [expr {$tot / 1000}]"
set rows {}
foreach k [array names n] { lappend rows [list $l($k) $k] }
foreach r [lrange [lsort -real -decreasing -index 0 $rows] 0 44] {
  set k [lindex $r 1]
  puts [format "%-36s nets %6d mm %8.1f pins/net %6.1f um/net %6.1f" $k $n($k) [expr {$l($k)/1000}] [expr {double($p($k))/$n($k)}] [expr {$l($k)/$n($k)}]]
}
