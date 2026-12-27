# Rows that hang on the free end of M5. pdngen sets its straps of M6 at a fixed distance from the lower edge; what is left above the last one is fed from one
# side only, through stripes of M5 as narrow as a signal wire. In hbf_die_pins that were 8 um with the densest rows of the macro, the registers at the upper edge:
# 35.2 mV on VDD and 37.1 on VSS there (allowed: 35 on both together), 13.4 at the lower edge (drop.tcl, 26 December).
# This puts short pieces of M6 there: from every stripe of M7 to the stripe of M5 on both sides, one as high as the wires on M6 allow and one halfway down.
# Nothing else changes. Two uses: before the routing (a .tcl after pdngen calls strap_more), and in a finished layout (step "straps" of all.sh, lay.py straps).
# On an HBF band the drop can peak between M6 stripes, far from either end.
# Inside each given rectangle, try a short bridge near its centre for each rail.
proc strap_more {{least 3.0} {windows {}}} {
  set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]; set room [expr {int(0.096 * $u)}]; set end [expr {int(0.024 * $u)}]; set grid [expr {int(0.016 * $u)}]
  array set at {}; set last 0
  foreach name {VDD VSS} {
    foreach l {M5 M6 M7} { set at($name,$l) {} }
    foreach wire [[$block findNet $name] getSWires] { foreach b [$wire getWires] {
      if {[$b isVia]} {
        set v [$b getBlockVia]; if {$v eq "NULL"} { continue }
        set l [[$v getBottomLayer] getName]; if {$l in {M5 M6}} { set via($l) $v }
      } elseif {[set l [[$b getTechLayer] getName]] in {M5 M6 M7} && [$b getWireShapeType] eq "STRIPE"} {
        lappend at($name,$l) [list [$b xMin] [$b yMin] [$b xMax] [$b yMax]]; set swire($name) $wire; if {$l eq "M6"} { set m6 [$b getTechLayer]; set last [expr {max($last, [$b yMax])}]; set high [expr {[$b yMax] - [$b yMin]}]; set foot($name) [$b yMin] }
      }
    } }
    foreach l {M5 M6 M7} { set at($name,$l) [lsort -integer -index 0 [lsort -unique $at($name,$l)]]; if {![llength $at($name,$l)]} { return "nothing to do: no straps of $l on $name" } }
  }
  set top 0; foreach b $at(VDD,M5) { set top [expr {max($top, [lindex $b 3])}] }
  if {![llength $windows] && $top - $last < $least * $u} { return "nothing to do: the last strap of M6 ends [expr {1.0 * ($top - $last) / $u}] um below the end of M5" }
  # what is on M6 up there: wires, the metal of their vias, pins
  set busy {}; set low [expr {$last - $room}]
  if {[llength $windows]} {
    set low 0
    foreach name {VDD VSS} { lappend busy {*}$at($name,M6) }
  }
  odb::dbWirePathItr sm_it; odb::dbWirePath sm_path; odb::dbWirePathShape sm_shape
  foreach net [$block getNets] {
    if {[$net getSigType] in {POWER GROUND}} { continue }
    foreach t [$net getBTerms] { foreach p [$t getBPins] { foreach b [$p getBoxes] { if {[[$b getTechLayer] getName] eq "M6" && [$b yMax] > $low} { lappend busy [list [$b xMin] [$b yMin] [$b xMax] [$b yMax]] } } } }
    set wire [$net getWire]; if {$wire eq "NULL"} { continue }
    sm_it begin $wire
    while {[sm_it getNextPath sm_path]} { while {[sm_it getNextShape sm_shape]} {
      set s [sm_shape cget -shape]
      if {![$s isVia]} { if {[[$s getTechLayer] getName] eq "M6" && [$s yMax] > $low} { lappend busy [list [$s xMin] [$s yMin] [$s xMax] [$s yMax]] }; continue }
      if {[$s yMax] <= $low} { continue }
      set v [$s getTechVia]; if {$v eq "NULL"} { set v [$s getVia] }; lassign [$s getViaXY] x y
      foreach b [$v getBoxes] { if {[[$b getTechLayer] getName] eq "M6"} { lappend busy [list [expr {$x + [$b xMin]}] [expr {$y + [$b yMin]}] [expr {$x + [$b xMax]}] [expr {$y + [$b yMax]}]] } }
    } }
  }
  set lines {}; set n 0; set none 0
  set parts {top middle}
  if {[llength $windows]} { set parts $windows }
  foreach part $parts {
    if {[llength $windows]} {
      lassign [lmap x $part {expr {round($x * $u)}}] west south east north
    }
    foreach name {VDD VSS} {
      foreach seven $at($name,M7) {
        lassign $seven a0 a1 a2 a3; set left ""; set right ""
        if {[llength $windows] && ($a0 < $west || $a2 > $east)} { continue }
        foreach b $at($name,M5) { if {[lindex $b 2] <= $a0} { set left $b } elseif {[lindex $b 0] >= $a2 && $right eq ""} { set right $b } }
        set ends {}; foreach b [list $left $right] { if {$b ne ""} { lappend ends $b } }; if {![llength $ends]} { continue }
        set x0 [expr {min($a0, [lindex $ends 0 0])}]; set x1 [expr {max($a2, [lindex $ends end 2])}]
        set most $a3; foreach b $ends { set most [expr {min($most, [lindex $b 3])}] }; set most [expr {$most - $end - $high}]      ;# lower edge of the highest place
        if {[llength $windows]} {
          if {$x0 < $west || $x1 > $east} { continue }
          set floor [expr {max($south, $a1 + $end)}]
          foreach b $ends { set floor [expr {max($floor, [lindex $b 1] + $end)}] }
          set most [expr {min($most, $north - $high)}]
          set want [expr {($south + $north - $high) / 2}]
          set y [strap_gap $busy $x0 $x1 $floor $most $want $high $room]
        } else {
          # places on the grid of the straps that are there, the nearest to the wanted height first
          set want [expr {$part eq "top" ? $most : ($last + $most) / 2}]; set y ""
          for {set k 0} {$k * $grid <= $most - $last} {incr k} {
            foreach way {-1 1} {
              set try [expr {$foot($name) + int(round(1.0 * ($want - $foot($name)) / $grid)) * $grid + $way * $k * $grid}]; if {$try > $most || $try < $last + $room} { continue }
              set free 1; foreach b $busy { lassign $b b0 b1 b2 b3; if {$b0 < $x1 + $room && $b2 > $x0 - $room && $b1 < $try + $high + $room && $b3 > $try - $room} { set free 0; break } }
              if {$free} { set y $try; break }
            }
            if {$y ne ""} { break }
          }
        }
        if {$y eq "" || $part eq "middle" && $y > $want + $u} { incr none; continue }
        set mid [expr {$y + $high / 2}]; lappend busy [list $x0 $y $x1 [expr {$y + $high}]]; incr n
        odb::dbSBox_create $swire($name) $m6 $x0 $y $x1 [expr {$y + $high}] STRIPE
        foreach b $ends { odb::dbSBox_create $swire($name) $via(M5) [expr {([lindex $b 0] + [lindex $b 2]) / 2}] $mid STRIPE }
        odb::dbSBox_create $swire($name) $via(M6) [expr {($a0 + $a2) / 2}] $mid STRIPE
        lappend lines [format "%s %s %.3f..%.3f at %.3f" $name $part [expr {1.0 * $x0 / $u}] [expr {1.0 * $x1 / $u}] [expr {1.0 * $y / $u}]]
      }
    }
  }
  foreach l $lines { puts "STRAP $l" }
  if {[llength $windows]} {
    if {!$n} { error "no free M6 strap locations in the given windows" }
    return "$n pieces of M6 inside the band, no room for $none"
  }
  return "$n pieces of M6 above the last strap at [expr {1.0 * $last / $u}] um, no room for $none"
}
# Search in integer database units. In a gap, the closest legal lower
# edge is the desired position clamped to the two clearance boundaries.
proc strap_gap {busy x0 x1 floor most want high room} {
  set blocked {}
  foreach b $busy {
    lassign $b a b0 c b1
    if {$a >= $x1 + $room || $c <= $x0 - $room} { continue }
    if {$b0 >= $most + $high + $room || $b1 <= $floor - $room} { continue }
    lappend blocked [list [expr {$b0 - $room - $high}] [expr {$b1 + $room}]]
  }
  set best ""
  foreach gap [concat [lsort -integer -index 0 $blocked] [list [list $most $most]]] {
    lassign $gap stop next
    if {$floor <= $stop} {
      set y [expr {max($floor, min($want, $stop))}]
      if {$best eq "" || abs($y - $want) < abs($best - $want)} { set best $y }
    }
    set floor [expr {max($floor, $next)}]
    if {$floor > $most} { break }
  }
  return $best
}
if {[info exists ::env(STRAPS)]} {                                         ;# all.sh: from the finished layout to where the flow makes its last files
  set r /work/results/$::env(NODE)/$::env(BLOCK)/base; read_db $r/6_final.odb
  set windows {}
  if {[info exists ::env(STRAP_WINDOWS)]} { set windows $::env(STRAP_WINDOWS) }
  puts "STRAPS [strap_more 3.0 $windows]"
  write_db $r/5_2_route.odb; file copy -force $r/6_final.sdc $r/5_2_route.sdc
}
