# The registers of a clock gate divided once more, right before the clock tree: placement has moved them since split_gates.tcl, and clock_tree_synthesis
# copies every gate whose registers stand more than 50 um apart by itself; its copies hang in the tree of another region then (260 ps skew, hbf_rd_core).
# All copies of a gate (<name>, <name>_s<i>) are taken together; every group of at most GATE_SINKS registers in GATE_SPREAD um (half outline, default 30)
# gets the nearest copy, put into its middle. Copies are added (enable from the nearest one) or taken out as needed. Same function as before.
# The size follows the number of registers, so that all gates have nearly the same delay.
proc gg_mid {it} { set b [[$it getInst] getBBox]; return [list [expr {([$b xMin] + [$b xMax]) / 2}] [expr {([$b yMin] + [$b yMax]) / 2}]] }
proc gg_cut {points max spread} {                        ;# {x y pin}: across the longer side, at the widest gap in the middle third
  set n [llength $points]
  foreach i {0 1} { set v [lsort -integer [lmap p $points { lindex $p $i }]]; set size($i) [expr {[lindex $v end] - [lindex $v 0]}] }
  if {$n == 1 || ($n <= $max && $size(0) + $size(1) <= $spread)} { return [list $points] }
  set i [expr {$size(1) > $size(0)}]; set points [lsort -integer -index $i $points]
  set k [expr {int(ceil(double($n) / $max))}]
  if {$k > 1} { set a [expr {$n - ($k - $k / 2) * $max}]; set b [expr {($k / 2) * $max}] } else { set a 1; set b [expr {$n - 1}] }      ;# both halves still fit their gates
  set at [expr {max(1, $a)}]; set best -1
  for {set j $at} {$j <= min($n - 1, $b)} {incr j} { set gap [expr {[lindex $points $j $i] - [lindex $points $j-1 $i]}]; if {$gap > $best} { set best $gap; set at $j } }
  return [concat [gg_cut [lrange $points 0 $at-1] $max $spread] [gg_cut [lrange $points $at end] $max $spread]]
}
proc gate_groups {max um} {
  set block [ord::get_db_block]; set spread [expr {round($um * [$block getDbUnitsPerMicron])}]; set new 0; set out 0; set all 0; set wide 0
  foreach i [$block getInsts] { if {[string match ICG* [[$i getMaster] getName]]} { regsub {_s\d+$} [$i getName] {} base; lappend family($base) $i } }
  foreach base [lsort [array names family]] {
    set points {}
    foreach g $family($base) { foreach t [[[$g findITerm GCLK] getNet] getITerms] { if {[$t isInputSignal]} { lappend points [list {*}[gg_mid $t] $t] } } }
    if {![llength $points]} { continue }
    set free $family($base); set old $free; set k 0
    foreach group [gg_cut $points $max $spread] {
      set xs [lsort -integer [lmap p $group {lindex $p 0}]]; set ys [lsort -integer [lmap p $group {lindex $p 1}]]
      set x [expr {([lindex $xs 0] + [lindex $xs end]) / 2}]; set y [expr {([lindex $ys 0] + [lindex $ys end]) / 2}]; incr all
      set wide [expr {max($wide, [lindex $xs end] - [lindex $xs 0] + [lindex $ys end] - [lindex $ys 0])}]
      set near {}; set best 1e18
      foreach g [expr {[llength $free] ? $free : $old}] { lassign [$g getLocation] gx gy; set d [expr {abs($gx - $x) + abs($gy - $y)}]; if {$d < $best} { set best $d; set near $g } }
      if {[llength $free]} { set g $near; set free [lsearch -all -inline -not -exact $free $g] } else {
        while {[$block findInst ${base}_s[incr k]] ne "NULL" || [$block findNet ${base}_c$k] ne "NULL"} {}
        set g [odb::dbInst_create $block [$near getMaster] ${base}_s$k]; incr new
        foreach t [$near getITerms] { if {[$t isInputSignal] && [$t getNet] ne "NULL"} { [$g findITerm [[$t getMTerm] getName]] connect [$t getNet] } }
        set n [odb::dbNet_create $block ${base}_c$k]; $n setSigType CLOCK; [$g findITerm GCLK] connect $n
      }
      lappend todo [list $g $group $x $y]
    }
    foreach g $free { incr out; lappend gone $g }
  }
  foreach e $todo { lassign $e g group x y; foreach p $group { [lindex $p 2] disconnect } }
  foreach e $todo {
    lassign $e g group x y; set n [[$g findITerm GCLK] getNet]; foreach p $group { [lindex $p 2] connect $n }
    set k [llength $group]; set m ICGx[expr {$k <= 4 ? 1 : $k <= 9 ? 2 : $k <= 15 ? 3 : 5}]_ASAP7_75t_R
    if {[[$g getMaster] getName] ne $m} { $g swapMaster [[ord::get_db] findMaster $m] }
    $g setOrient R0; $g setLocation $x $y; $g setPlacementStatus PLACED
  }
  if {[info exists gone]} { foreach g $gone { set n [[$g findITerm GCLK] getNet]; odb::dbInst_destroy $g; odb::dbNet_destroy $n } }
  global_connect
  puts "gate_groups: [array size family] gates, $all groups of at most $max registers, widest [expr {$wide / [$block getDbUnitsPerMicron]}] um, $new copies more, $out less"
}
gate_groups [expr {[info exists ::env(GATE_SINKS)] && $::env(GATE_SINKS) ne "" ? $::env(GATE_SINKS) : 40}] [expr {[info exists ::env(GATE_SPREAD)] ? $::env(GATE_SPREAD) : 30}]
