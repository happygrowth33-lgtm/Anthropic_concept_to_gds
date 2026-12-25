# Behind the global placement: first the two flip-flops of every synchroniser come together (their wires take no repeater, so they have to be
# short before the ways are planned) and stay there, then registers and repeaters of the long ways.
# Groups and names are those of sync_pairs.tcl. Its search for a free place looks at every fixed cell in every row, 38,680 x 13,004 here, hours;
# this one sorts the fixed cells by row once and looks only at rows near by.
set f [open /proj/flow/sync_pairs.tcl]; set sp_text [read $f]; close $f
eval [string range $sp_text 0 [string first "\nset sp_all " $sp_text]]
proc sp_place {groups} {
  foreach g $groups { foreach i [lindex $g 0] { $i setPlacementStatus PLACED } }   ;# some stand FIRM already: the way plan has given them a place
  foreach r [[ord::get_db_block] getRows] {
    set b [$r getBBox]; lappend rows([$b yMin]) [list [$b xMin] [$b xMax] [$r getOrient] [[$r getSite] getWidth]]
  }
  foreach i [[ord::get_db_block] getInsts] {                 ;# macros need no look: the rows end in front of them
    if {[$i isFixed] && ![$i isBlock]} { set b [$i getBBox]; lappend taken([$b yMin]) [list [$b xMin] [$b xMax]] }
  }
  set far 0
  foreach g $groups {
    set insts [lindex $g 0]; set w 0; foreach i $insts { incr w [[$i getMaster] getWidth] }
    set b [[lindex $insts 0] getBBox]; set x0 [$b xMin]; set y0 [$b yMin]; set best {}; set cost 1e18
    foreach y [lsort -command [list sp_near $y0] [array names rows]] {
      if {abs($y - $y0) >= $cost} { break }
      set used [expr {[info exists taken($y)] ? $taken($y) : {}}]
      foreach r $rows($y) {
        lassign $r lo hi orient site
        # candidates: the place itself and both sides of everything that stands in this row
        set places [list $x0]; foreach t $used { lappend places [lindex $t 1] [expr {[lindex $t 0] - $w}] }
        foreach x $places {
          set x [expr {$lo + (max($lo, min($x, $hi - $w)) - $lo) / $site * $site}]; set c [expr {abs($x - $x0) + abs($y - $y0)}]
          if {$x + $w > $hi || $c >= $cost} { continue }
          set free 1; foreach t $used { if {$x < [lindex $t 1] && $x + $w > [lindex $t 0]} { set free 0; break } }
          if {$free} { set cost $c; set best [list $x $y $orient] }
        }
      }
    }
    if {$best eq ""} { error "sync_pairs: no room for [[lindex $insts 0] getName]" }
    lassign $best x y orient; lappend taken($y) [list $x [expr {$x + $w}]]
    foreach i $insts { $i setOrient $orient; $i setLocation $x $y; $i setPlacementStatus FIRM; set ::wp_keep([$i getName]) 1; incr x [[$i getMaster] getWidth] }
    set far [expr {max($far, $cost)}]
  }
  return $far
}
set sp_all [sp_groups]; set sp_t [clock seconds]; set sp_far [sp_place $sp_all]
puts "sync_pairs: [llength $sp_all] pairs side by side, moved by at most [format %.2f [ord::dbu_to_microns $sp_far]] um, [expr {[clock seconds] - $sp_t}] s"
source /proj/flow/way_plan.tcl
