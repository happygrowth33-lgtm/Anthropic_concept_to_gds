# Registers at planned places, PRE_ and POST_GLOBAL_PLACE_TCL of a core whose edges are far from its logic. A chain of registers is as long
# wherever they stand, so the placer leaves some of them half way in a channel between two memories, and logic that needs their contents in
# the same cycle goes there and back. $REG_PLAN, a line each: x0 y0 x1 y1 of a box in um, then patterns of names of registers; they are spread
# evenly over the box and stay there while everything else is placed around them. Afterwards the legaliser and the repair may move them.
set block [ord::get_db_block]
if {![info exists ::reg_plan]} {
  set ::reg_plan {}
  set f [open $::env(REG_PLAN)]; set lines [split [read $f] "\n"]; close $f
  foreach l $lines {
    set l [string trim [regsub {#.*} $l ""]]; if {$l eq ""} continue
    lassign $l x0 y0 x1 y1; set hit {}
    foreach i [$block getInsts] {
      if {![string match DFF* [[$i getMaster] getName]]} continue
      set n [string map {\\ {}} [$i getName]]
      foreach p [lrange $l 4 end] { if {[string match $p $n]} { lappend hit [list $n $i]; break } }
    }
    if {![llength $hit]} { error "no register is called [lrange $l 4 end]" }
    set hit [lsort -dictionary -index 0 $hit]; set n [llength $hit]
    set rows [expr {max(1, int(($y1 - $y0) / 0.81))}]; set cols [expr {($n + $rows - 1) / $rows}]; set dx [expr {($x1 - $x0) / $cols}]
    if {$dx < 1.6} { error "[llength $hit] registers do not fit into $x0 $y0 $x1 $y1: $dx um each" }
    set k 0
    foreach h $hit {
      set x [expr {$x0 + $k / $rows * $dx}]; set y [expr {$y0 + $k % $rows * 0.81}]; incr k; set i [lindex $h 1]
      $i setLocation [expr {540 + int(round(($x - 0.54) / 0.054)) * 54}] [expr {540 + int(round(($y - 0.54) / 0.27)) * 270}]
      $i setPlacementStatus FIRM; lappend ::reg_plan [$i getName]
    }
    puts [format "registers at planned places: %4d in %.0f %.0f %.0f %.0f, %d columns of %d: %s" $n $x0 $y0 $x1 $y1 $cols $rows [lrange $l 4 end]]
  }
} else {
  set k 0; foreach n $::reg_plan { set i [$block findInst $n]; if {$i ne "NULL"} { $i setPlacementStatus PLACED; incr k } }
  puts "registers at planned places: $k of [llength $::reg_plan] free again"
}
