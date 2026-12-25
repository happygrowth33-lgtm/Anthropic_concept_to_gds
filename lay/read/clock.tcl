# When does the clock arrive? Registers, macros and memories by height, and by what stands in front of them (a clock gate or not). STAGE after the clock tree.
source /read/paths_head.tcl
set_propagated_clock [all_clocks]
set block [ord::get_db_block]; set H 100; set all {}
foreach i [$block getInsts] {
  set m [[$i getMaster] getName]; set b [$i getBBox]; set y [expr {([$b yMin] + [$b yMax]) / 2000.0}]
  if {[string match DFF* $m]} { set pin CLK; set k reg } elseif {[$i isBlock]} { set pin clk; set k [regsub {^hbf_(rd_)?|^ram2p_} $m {}] } elseif {[string match ICG* $m]} { set pin CLK; set k gate } else continue
  set t [$i findITerm $pin]; if {$t eq "NULL"} continue
  if {$k eq "reg"} { set d [[$t getNet] getFirstOutput]; for {set n 0} {$n < 12 && $d ne "NULL"} {incr n} { set dm [[[$d getInst] getMaster] getName]; if {[string match ICG* $dm]} { set k gated; break }; set in [[$d getInst] findITerm A]; if {$in eq "NULL"} break; set d [[$in getNet] getFirstOutput] } }
  set a [get_property [get_pins [$i getName]/$pin] arrival_max_rise]
  if {![string is double -strict $a]} { incr none($k); continue }
  lappend all $a; if {$k in {reg gated gate}} { set z "$k [format %4d [expr {int($y / $H) * $H}]]" } else { set z "$k at [format %4.0f $y]" }
  lappend at($z) $a
}
proc five {v} { set v [lsort -real $v]; set n [llength $v]; return [format "%6d  min %6.0f  5%% %6.0f  median %6.0f  95%% %6.0f  max %6.0f" $n [lindex $v 0] [lindex $v [expr {$n / 20}]] [lindex $v [expr {$n / 2}]] [lindex $v [expr {$n * 19 / 20}]] [lindex $v end]] }
puts "all: [five $all]"; foreach k [array names none] { puts "without a clock: $k $none($k)" }
foreach z [lsort [array names at]] { puts "[format %-26s $z] [five $at($z)]" }
exit
