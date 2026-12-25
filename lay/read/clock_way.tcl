# The way of the clock to some registers: driver, place, arrival, length of the wire. AT = heights in um, one register next to each. STAGE after the clock tree.
source /read/paths_head.tcl
set_propagated_clock [all_clocks]
set block [ord::get_db_block]
proc mid {i} { set b [$i getBBox]; return [list [expr {([$b xMin] + [$b xMax]) / 2000.0}] [expr {([$b yMin] + [$b yMax]) / 2000.0}]] }
foreach h $::env(AT) {
  set best 1e9; foreach i [$block getInsts] { if {[string match DFF* [[$i getMaster] getName]]} { set d [expr {abs([lindex [mid $i] 1] - $h)}]; if {$d < $best} { set best $d; set r $i } } }
  set way {}; set t [$r findITerm CLK]
  while {1} {
    lappend way $t; set d [[$t getNet] getFirstOutput]; if {$d eq "NULL"} break
    set i [$d getInst]; set t [$i findITerm A]; if {$t eq "NULL"} { set t [$i findITerm CLK] }; if {$t eq "NULL"} break
  }
  puts "== [$r getName]"; set last {}; set a0 0
  foreach t [lreverse $way] {
    set i [$t getInst]; set p [mid $i]; set a [get_property [get_pins [$i getName]/[[$t getMTerm] getName]] arrival_max_rise]; if {![string is double -strict $a]} { set a 0 }
    set s [get_property [get_pins [$i getName]/[[$t getMTerm] getName]] slew_max]
    puts [format "%7.1f %6.1f  slew %5.1f  %6.1f um  (%5.1f %6.1f) %-10s fan %3d  %s" $a [expr {$a - $a0}] $s [expr {$last eq {} ? 0 : abs([lindex $p 0] - [lindex $last 0]) + abs([lindex $p 1] - [lindex $last 1])}] {*}$p \
      [string map {_ASAP7_75t_R {}} [[$i getMaster] getName]] [expr {[[$t getNet] getITermCount] - 1}] [$i getName]]
    set last $p; set a0 $a
  }
}
exit
