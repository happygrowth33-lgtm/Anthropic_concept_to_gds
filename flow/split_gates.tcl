# Clock gates with many registers behind them. Synthesis makes one gate for all registers with the same enable, however far they stand
# apart; the clock tree then needs a second tree behind the gate, and those registers tick 100 to 150 ps later than the others (measured:
# ucie_adapter_wrap, 2,048 registers over 435 um, tree 342 to 475 ps). Here such a gate is doubled until every copy has at most GATE_SINKS
# registers (default 40) that stand close together. The copies take part in the main tree like registers. The enable needs longer to
# reach them all; nothing changes in the function.
# Use in <block>.mk:   export PRE_RESIZE_TCL = /proj/flow/split_gates.tcl     (after the global placement, before slews are repaired)
set sg_max [expr {[info exists ::env(GATE_SINKS)] && $::env(GATE_SINKS) ne "" ? $::env(GATE_SINKS) : 40}]

# points {x y pin} in groups of at most max: always cut across the longer side
proc sg_cut {points max} {
  set n [llength $points]
  if {$n <= $max} { return [list $points] }
  foreach i {0 1} { set v [lsort -integer [lmap p $points { lindex $p $i }]]; set size($i) [expr {[lindex $v end] - [lindex $v 0]}] }
  set points [lsort -integer -index [expr {$size(1) > $size(0)}] $points]
  set k [expr {($n + $max - 1) / $max}]
  set half [expr {$n * ($k / 2) / $k}]
  return [concat [sg_cut [lrange $points 0 $half-1] $max] [sg_cut [lrange $points $half end] $max]]
}

set sg_block [ord::get_db_block]
set sg_gates 0; set sg_new 0
foreach gate [$sg_block getInsts] {
  if {![string match ICG* [[$gate getMaster] getName]]} { continue }
  set out [$gate findITerm GCLK]; set net [$out getNet]
  if {$net eq "NULL"} { continue }
  set points {}
  foreach it [$net getITerms] {
    if {[$it isOutputSignal]} { continue }
    set b [[$it getInst] getBBox]
    lappend points [list [expr {([$b xMin] + [$b xMax]) / 2}] [expr {([$b yMin] + [$b yMax]) / 2}] $it]
  }
  if {[llength $points] <= $sg_max} { continue }
  incr sg_gates
  set i 0
  foreach group [sg_cut $points $sg_max] {
    set x 0; set y 0
    foreach p $group { incr x [lindex $p 0]; incr y [lindex $p 1] }
    set x [expr {$x / [llength $group]}]; set y [expr {$y / [llength $group]}]
    if {$i == 0} { set g $gate } else {
      set g [odb::dbInst_create $sg_block [$gate getMaster] "[$gate getName]_s$i"]
      foreach it [$gate getITerms] {
        if {[$it getNet] eq "NULL" || [$it isOutputSignal]} { continue }
        [$g findITerm [[$it getMTerm] getName]] connect [$it getNet]
      }
      set n [odb::dbNet_create $sg_block "[$net getName]_s$i"]
      $n setSigType CLOCK
      [$g findITerm GCLK] connect $n
      foreach p $group { set it [lindex $p 2]; $it disconnect; $it connect $n }
      incr sg_new
    }
    $g setOrient R0; $g setLocation $x $y; $g setPlacementStatus PLACED
    incr i
  }
}
puts "split_gates: $sg_gates clock gates with more than $sg_max registers, $sg_new copies made"
