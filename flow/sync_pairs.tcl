# Synchronisers: the two flip-flops of every hbf_sync_ff (registers `meta` and `q`) stand side by side in one row, with nothing between
# them but the inverter that this library needs there (its flip-flops give out QN). Source it twice, in <block>.mk:
#   export PRE_FLOORPLAN_TCL    = /proj/flow/sync_pairs.tcl    the wires between the two are closed for every repair: no buffer, no copy
#   export PRE_DETAIL_PLACE_TCL = /proj/flow/sync_pairs.tcl    every group goes to the free place nearest to where the global placement
#                                                              has its first flip-flop, and stays there
# The synthesis cannot touch them either: hbf_sync_ff is a module that is kept. sync_check.tcl shows the result.
proc sp_load {net who} {                        ;# the only cell that a wire goes to
  set l [lsearch -all -inline -not -exact [lmap t [$net getITerms] { expr {[$t isOutputSignal] ? "" : $t} }] ""]
  if {[llength $l] != 1 || [llength [$net getBTerms]]} { error "sync_pairs: [llength $l] loads behind $who instead of one" }
  return [[lindex $l 0] getInst]
}
# {flip-flop, inverter, flip-flop} of every synchronised bit, and the wires between them
proc sp_groups {} {
  set all {}
  foreach a [[ord::get_db_block] getInsts] {
    # by name and by kind: the flow calls a tie cell after the flip-flop that it feeds
    if {![string match *meta\$_DFF* [$a getName]] || ![string match DFF* [[$a getMaster] getName]]} { continue }
    set n1 [[$a findITerm QN] getNet]; set i [sp_load $n1 [$a getName]]
    set n2 [[$i findITerm Y] getNet];  set b [sp_load $n2 [$i getName]]
    if {![string match INVx* [[$i getMaster] getName]] || ![string match DFF* [[$b getMaster] getName]]} { error "sync_pairs: [$a getName] does not go straight to its partner" }
    lappend all [list [list $a $i $b] [list $n1 $n2]]
  }
  return $all
}
proc sp_place {groups} {
  set rows {}
  foreach r [[ord::get_db_block] getRows] {
    set b [$r getBBox]
    lappend rows [list [$b yMin] [$b xMin] [$b xMax] [$r getOrient] [[$r getSite] getWidth]]
    set taken([$b yMin]) {}
  }
  foreach i [[ord::get_db_block] getInsts] {
    if {![$i isFixed]} { continue }
    set b [$i getBBox]
    foreach r $rows { set y [lindex $r 0]; if {$y >= [$b yMin] && $y < [$b yMax]} { lappend taken($y) [list [$b xMin] [$b xMax]] } }
  }
  set far 0
  foreach g $groups {
    set insts [lindex $g 0]
    set w 0; foreach i $insts { incr w [[$i getMaster] getWidth] }
    set b [[lindex $insts 0] getBBox]; set x0 [$b xMin]; set y0 [$b yMin]
    set best {}; set cost 1e18
    foreach r [lsort -integer -index 0 -command [list sp_near $y0] $rows] {
      lassign $r y lo hi orient site
      if {abs($y - $y0) >= $cost} { break }
      # candidates: the place itself and both sides of everything that stands in this row
      set places [list $x0]; foreach t $taken($y) { lappend places [lindex $t 1] [expr {[lindex $t 0] - $w}] }
      foreach x $places {
        set x [expr {$lo + (max($lo, min($x, $hi - $w)) - $lo) / $site * $site}]
        set free 1; foreach t $taken($y) { if {$x < [lindex $t 1] && $x + $w > [lindex $t 0]} { set free 0; break } }
        set c [expr {abs($x - $x0) + abs($y - $y0)}]
        if {$free && $x + $w <= $hi && $c < $cost} { set cost $c; set best [list $x $y $orient] }
      }
    }
    if {$best eq ""} { error "sync_pairs: no room for [[lindex $insts 0] getName]" }
    lassign $best x y orient
    lappend taken($y) [list $x [expr {$x + $w}]]
    foreach i $insts { $i setOrient $orient; $i setLocation $x $y; $i setPlacementStatus FIRM; incr x [[$i getMaster] getWidth] }
    set far [expr {max($far, $cost)}]
  }
  return $far
}
proc sp_near {y0 a b} { expr {abs($a - $y0) - abs($b - $y0)} }

set sp_all [sp_groups]
if {![llength $sp_all]} { error "sync_pairs: no register `meta` found" }
if {[[lindex [lindex [lindex $sp_all 0] 0] 0] isPlaced]} {
  puts "sync_pairs: [llength $sp_all] pairs side by side, moved by at most [format %.2f [ord::dbu_to_microns [sp_place $sp_all]]] um"
} else {
  foreach g $sp_all { foreach n [lindex $g 1] { $n setDoNotTouch 1 } }
  puts "sync_pairs: [llength $sp_all] pairs, their wires are closed for repairs"
}
