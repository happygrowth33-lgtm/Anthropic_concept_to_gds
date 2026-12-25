# Nets between ports at the lower edge and macros (or cells): by base name, how many, how many loads, how long
read_db /in/$::env(DB); set block [ord::get_db_block]
proc mid {b} { list [expr {([$b xMin]+[$b xMax])/2000.0}] [expr {([$b yMin]+[$b yMax])/2000.0}] }
foreach bt [$block getBTerms] {
  lassign [mid [$bt getBBox]] x y; if {$y > 10} { continue }
  set net [$bt getNet]; set base [regsub -all {\\?\[\d+\\?\]} [$bt getName] {}]; set k {}; set len 0
  foreach t [$net getITerms] { set i [$t getInst]; if {[$i isBlock]} { set p [mid [$t getBBox]]; lappend k [string map {u_channel. {} \\ {}} [$i getName]] } else { set p [mid [$i getBBox]]; lappend k cell }
    set len [expr {max($len, abs([lindex $p 0] - $x) + abs([lindex $p 1] - $y))}] }
  set key "$base [lsort $k]"; incr n($key); lappend l($key) $len
}
foreach key [lsort [array names n]] { set v [lsort -real $l($key)]; puts [format "%5d %-60s length %.0f .. %.0f, half below %.0f" $n($key) $key [lindex $v 0] [lindex $v end] [lindex $v [expr {[llength $v] / 2}]]] }
exit
