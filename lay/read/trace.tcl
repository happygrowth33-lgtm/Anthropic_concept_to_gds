# Wire length by what really drives it: every net is counted for the first driver behind its buffers and inverters.
# Kinds: memory (group, half), macro pin, register name, port, logic. ODB, ROWS in the environment. Boxes of the pins, um.
read_db $::env(ODB); set block [ord::get_db_block]; set u [expr {double([$block getDbUnitsPerMicron])}]
proc driver {net} { set t [$net getFirstOutput]; return $t }
array set root {}
proc root_of {net} {
  global root; set id [$net getId]; set way {}
  while {![info exists root($id)]} {
    set t [$net getFirstOutput]
    if {$t eq "NULL"} { set root($id) "port [regsub -all {\\?\[.*} [$net getName] {}]"; break }
    set i [$t getInst]; set m [[$i getMaster] getName]
    if {[regexp {^(BUF|INV|HB|CKINV)} $m]} {
      set in ""; foreach x [$i getITerms] { if {[$x isInputSignal]} { set in $x } }
      set up [expr {$in eq "" ? "NULL" : [$in getNet]}]
      if {$up eq "NULL"} { set root($id) "open"; break }
      lappend way $id; set net $up; set id [$net getId]; if {[llength $way] > 300} { set root($id) loop; break }
      continue
    }
    set n [string map {\\ {}} [$i getName]]
    if {[string match ram2p* $m]} { regsub {\.m\.col.*} $n {} n; set k "memory $n" } elseif {[[$i getMaster] isBlock]} { set k "macro [regsub {\[\d+\]$} $n {}]/[regsub {\[\d+\]$} [[$t getMTerm] getName] {}]"
    } elseif {[string match DFF* $m]} { regsub {\$_DFF.*$} $n {} n; regsub {_reg.*$} $n {} n; regsub {\[\d+\]$} $n {} n; regsub -all {\d+} $n {#} n; set k "reg $n" } elseif {[string match ICG* $m]} { set k "gate" } else { set k "logic [regsub {x[\dpf]+_.*} $m {}]" }
    set root($id) $k; break
  }
  foreach w $way { set root($w) $root($id) }
  return $root($id)
}
set tot 0; array set l {}; array set c {}
foreach net [$block getNets] {
  if {[$net getSigType] in {POWER GROUND}} continue
  set b [$net getTermBBox]; set len [expr {([$b dx] + [$b dy]) / $u}]; set k [root_of $net]
  if {![info exists l($k)]} { set l($k) 0.0; set c($k) 0 }
  set l($k) [expr {$l($k) + $len}]; incr c($k); set tot [expr {$tot + $len}]
}
puts "total mm [format %.0f [expr {$tot / 1000}]]"; set rows {}
foreach k [array names l] { lappend rows [list $l($k) $c($k) $k] }
foreach r [lrange [lsort -real -decreasing -index 0 $rows] 0 [expr {[info exists ::env(ROWS)] ? $::env(ROWS) : 44}]] { puts [format "%8.1f mm %6d nets  %s" [expr {[lindex $r 0] / 1000}] [lindex $r 1] [lindex $r 2]] }
exit
