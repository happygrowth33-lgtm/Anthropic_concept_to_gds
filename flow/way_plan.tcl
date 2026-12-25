# Long ways of a block full of macros, by plan. Placer and resizer think in straight lines: they put the cells of a long way over the macros,
# the legaliser moves them into the next gap, on any side, and then the router has to cross macros. Here the free room is a comb: a spine along
# the right edge of the block and the gaps between the macros to the left of it. The same file is PRE_ and POST_GLOBAL_PLACE_TCL of <block>.mk:
#   before global placement  the registers of the long ways get the places that WAY_PLAN names:
#       wp_regs <x0 y0 x1 y1> <pattern> ...   registers whose names (without or with index) match one of the regular expressions, spread over the box
#                                             in the order of the pins they are connected to, so that the wires do not cross
#       wp_near <y0 y1> <pattern> ...         the same between two heights, each register at the x of the pin it is connected to
#       wp_skip <port> ...                    nets that are not touched (clocks)
#   after it                 cells over a macro go to the nearest free room, and every net between two rooms gets repeaters along the free
#                            way: to the spine, along it, into the other room
# Needs GPL_TIMING_DRIVEN = 0 (the placer would take the repeaters out again).
set ::wp_block [ord::get_db_block]
set ::wp_step 120; set ::wp_buf BUFx8_ASAP7_75t_R            ;# um between repeaters
if {![info exists ::wp_n]} { set ::wp_n 0; set ::wp_skipped {} }

proc wp_mid {b} { return [list [expr {([$b xMin] + [$b xMax]) / 2000.0}] [expr {([$b yMin] + [$b yMax]) / 2000.0}]] }
proc wp_name {i} { return [regsub -all {\$_.*|\[\d+\]} [string map {\\ {}} [$i getName]] {}] }
proc wp_macro {i} { return [$i isBlock] }
proc wp_xy {t} {                                             ;# where an iterm or a port is: pins of macros and ports themselves, else the cell
  if {[string match *BTerm* $t]} { return [wp_mid [$t getBBox]] }
  if {[wp_macro [$t getInst]]} { return [wp_mid [$t getBBox]] }
  return [wp_mid [[$t getInst] getBBox]]
}
proc wp_put {i x y status} {
  $i setLocation [expr {540 + int(round(($x - 0.54) / 0.054)) * 54}] [expr {540 + int(round(($y - 0.54) / 0.27)) * 270}]
  $i setPlacementStatus $status
}

# ---------------------------------------------------------------- the free rooms, from below: x0 y0 y1; all of them reach to the right edge
proc wp_find_rooms {} {
  set core [$::wp_block getCoreArea]; set ::wp_x1 [expr {[$core xMax] / 1000.0}]; set cuts {}; set boxes {}
  foreach i [$::wp_block getInsts] {
    if {![wp_macro $i]} { continue }
    set b [$i getBBox]; lappend boxes [lmap v [list [$b xMax] [$b yMin] [$b yMax]] { expr {$v / 1000.0} }]; lappend cuts {*}[lrange [lindex $boxes end] 1 2]
  }
  set ::wp_rooms {}; set lo [expr {[$core yMin] / 1000.0}]
  foreach hi [lsort -real -unique [concat $cuts [expr {[$core yMax] / 1000.0}]]] {
    if {$hi - $lo < 2} { continue }                          ;# edges of macros side by side
    set x0 [expr {[$core xMin] / 1000.0}]
    foreach b $boxes { lassign $b x a z; if {$a < $hi - 1 && $z > $lo + 1} { set x0 [expr {max($x0, $x + 0.6)}] } }
    if {$::wp_x1 - $x0 > 3} { lappend ::wp_rooms [list $x0 $lo $hi] }
    set lo $hi
  }
}
proc wp_room {x y} {                                         ;# number of the nearest room and how far it is
  set best -1; set far 1e9; set k 0
  foreach r $::wp_rooms {
    lassign $r x0 lo hi; set d [expr {max(0, $x0 - $x) + max(0, $lo - $y, $y - $hi)}]
    if {$d < $far} { set far $d; set best $k }; incr k
  }
  return [list $best $far]
}

# ---------------------------------------------------------------- registers at planned places
proc wp_key {i depth} {                                      ;# x of the nearest pin of a macro or placed register that hangs on this cell
  foreach out {1 0} {
    foreach t [$i getITerms] {
      if {[$t isOutputSignal] != $out || [$t getNet] eq "NULL" || [[$t getInst] isBlock]} { continue }
      set net [$t getNet]; if {[$net getITermCount] > 8} { continue }
      foreach o [concat [$net getITerms] [$net getBTerms]] {
        if {[string match *BTerm* $o]} { return [lindex [wp_xy $o] 0] }
        set j [$o getInst]; if {[$j getName] eq [$i getName]} { continue }
        if {[wp_macro $j] || [$j isFixed]} { return [lindex [wp_xy $o] 0] }
        if {$depth > 0 && ![string match *DFF* [[$j getMaster] getName]] && [set x [wp_key $j [expr {$depth - 1}]]] ne ""} { return $x }
      }
    }
  }
  return ""
}
proc wp_take {mid patterns} {                                ;# {x name register} of all that match, in the order of x; mid for those without a pin
  set hit {}
  foreach n [array names ::wp_ff] {
    set rest {}
    foreach i $::wp_ff($n) {                                 ;# the name without its index or, for single registers of a chain, with it
      set full [regsub {\$_.*} [string map {\\ {}} [$i getName]] {}]; set yes 0
      foreach p $patterns { if {[regexp "^(?:$p)\$" $n] || [regexp "^(?:$p)\$" $full]} { set yes 1; break } }
      if {$yes} { lappend hit $i } else { lappend rest $i }
    }
    set ::wp_ff($n) $rest
  }
  if {![llength $hit]} { error "way plan: no register is called $patterns" }
  set list {}; foreach i $hit { set k [wp_key $i 2]; lappend list [list [expr {$k eq "" ? $mid : $k}] [$i getName] $i] }
  return [lsort -real -index 0 [lsort -dictionary -index 1 $list]]
}
proc wp_near {y0 y1 args} {
  set list [wp_take 0 $args]; set rows [expr {int(($y1 - $y0) / 0.27)}]; set k 0
  foreach l $list { lassign $l x name i; wp_put $i $x [expr {$y0 + 0.27 * ($k % $rows)}] FIRM; lappend ::wp_fixed $i; incr k }
  puts "way plan: [llength $list] registers at their pins, y $y0 .. $y1, x [lmap l $list { expr {int([lindex $l 0])} }]: [lindex $args 0]"
}
proc wp_regs {x0 y0 x1 y1 args} {
  set list [wp_take [expr {($x0 + $x1) / 2}] $args]
  set n [llength $list]; set c [expr {max(1, int(($x1 - $x0) / 2.7))}]; set rows [expr {int(($y1 - $y0) / 0.27)}]; set c [expr {min($c, $n)}]
  set each [expr {($n + $c - 1) / $c}]; set step [expr {max(1, $rows / $each)}]
  for {set k 0} {$k < $n} {incr k} {
    set col [expr {$k / $each}]; set row [expr {$k % $each * $step + $col % $step}]
    wp_put [lindex $list $k 2] [expr {$x0 + $col * ($x1 - $x0) / $c}] [expr {$y0 + 0.27 * $row}] FIRM; lappend ::wp_fixed [lindex $list $k 2]
  }
  puts [format "way plan: %4d registers in %.0f %.0f %.0f %.0f, %d columns of %d rows, every %d rows: %s" $n $x0 $y0 $x1 $y1 $c $each $step [lindex $args 0]]
}
proc wp_skip {args} { lappend ::wp_skipped {*}$args }

# ---------------------------------------------------------------- repeaters
proc wp_rep {net x y} {                                      ;# a repeater at x y (some rows up or down, so that they do not pile up); its output net
  set k [incr ::wp_n]; lassign [lindex $::wp_rooms [lindex [wp_room $x $y] 0]] x0 lo hi
  set y [expr {min(max($y + 0.27 * ($k * 7 % 31 - 15), $lo + 0.8), $hi - 1.1)}]
  set i [odb::dbInst_create $::wp_block [[ord::get_db] findMaster $::wp_buf] wp_b$k]; wp_put $i [expr {min(max($x, $x0), $::wp_x1 - 1.0)}] $y PLACED
  set o [odb::dbNet_create $::wp_block wp_n$k]; [$i findITerm A] connect $net; [$i findITerm Y] connect $o
  return $o
}
proc wp_walk {net run x0 y0 x1 y1} {                         ;# along a straight piece; run = um since the last repeater. New net and run
  set len [expr {abs($x1 - $x0) + abs($y1 - $y0)}]; set at 0.0
  while {$run + $len - $at > $::wp_step} {
    set at [expr {$at + $::wp_step - $run}]; set run 0.0; set f [expr {$at / $len}]
    set net [wp_rep $net [expr {$x0 + ($x1 - $x0) * $f}] [expr {$y0 + ($y1 - $y0) * $f}]]
  }
  return [list $net [expr {$run + $len - $at}]]
}
proc wp_connect {terms net} { foreach t $terms { $t disconnect; $t connect $net } }
proc wp_way {net} {
  set d [$net getFirstOutput]
  if {$d eq "NULL"} { foreach b [$net getBTerms] { if {[$b getIoType] eq "INPUT"} { set d $b } } }
  if {$d eq "NULL"} { return 0 }
  lassign [wp_xy $d] xd yd; lassign [wp_room $xd $yd] rd far; if {$far > 5} { return 0 }
  set need 0; array unset at
  foreach t [concat [$net getITerms] [$net getBTerms]] {
    if {$t eq $d || ([string match *ITerm* $t] && ![$t isInputSignal])} { continue }
    lassign [wp_xy $t] x y; lassign [wp_room $x $y] r far
    if {$far > 5 || $r == $rd} { continue }                  ;# in a narrow channel between two macros, or beside the driver: stays on this net
    set lo [expr {min($r, $rd)}]; set hi [expr {max($r, $rd)}]; set x0 0
    foreach room [lrange $::wp_rooms $lo $hi] { set x0 [expr {max($x0, [lindex $room 0])}] }
    if {$xd < $x0 || $x < $x0 || abs($y - $yd) > $::wp_step} { set need 1 }
    lappend at($r) [list $t $x $y]; set edge($r) $x0
  }
  if {!$need} { return 0 }
  set before $::wp_n; set all [lsort -integer [array names at]]; set last [expr {abs([lindex $all end] - $rd) >= abs($rd - [lindex $all 0]) ? [lindex $all end] : [lindex $all 0]}]
  set x0 0; foreach r $all { set x0 [expr {max($x0, $edge($r))}] }
  # the column of this net in the spine: that of the driver, or of the farthest end, or one after the other over the whole width
  set xs [lindex $at($last) 0 1]
  if {$xd >= $x0 + 0.5} { set xs $xd } elseif {$xs < $x0 + 0.5} {
    set k [incr ::wp_col([format %.0f $x0])]; set xs [expr {$x0 + 0.5 + fmod($k * 0.618034, 1.0) * ($::wp_x1 - $x0 - 2.0)}]
  }
  lassign [lindex $::wp_rooms $rd] - lo hi; set yk [expr {min(max($yd, $lo + 1), $hi - 1)}]
  foreach side {up down} {
    set rooms [lmap r [expr {$side eq "up" ? $all : [lreverse $all]}] { expr {($side eq "up") == ($r > $rd) ? $r : [continue]} }]
    if {![llength $rooms]} { continue }
    lassign [wp_walk $net 0.0 $xd $yk $xs $yk] n run
    if {abs($xd - $xs) > 10} { set n [wp_rep $n $xs $yk]; set run 0.0 }                       ;# the corner
    set y $yk
    foreach r $rooms {
      set far [expr {$side eq "up" ? 1e9 : -1e9}]; set sinks {}; set near 1e9; set xn $xs
      foreach s $at($r) {
        lassign $s t x yy; lappend sinks $t; set far [expr {$side eq "up" ? min($far, $yy) : max($far, $yy)}]
        if {abs($x - $xs) < $near} { set near [expr {abs($x - $xs)}]; set xn $x }
      }
      lassign [lindex $::wp_rooms $r] - lo hi; set far [expr {min(max($far, $lo + 1), $hi - 1)}]
      lassign [wp_walk $n $run $xs $y $xs $far] n run; set y $far
      if {$near > 10 && ($near > 40 || $xn < $edge($r))} {                                  ;# round the corner into a gap
        lassign [wp_walk [wp_rep $n $xs $y] 0.0 $xs $y $xn $y] m -; wp_connect $sinks $m
      } else { wp_connect $sinks $n }
    }
  }
  return [expr {$::wp_n - $before}]
}

# ---------------------------------------------------------------- the two calls
if {![info exists ::wp_planned]} {
  set ::wp_planned 1; set ::wp_fixed {}; array unset ::wp_ff
  foreach i [$::wp_block getInsts] { if {[string match *DFF* [[$i getMaster] getName]]} { lappend ::wp_ff([wp_name $i]) $i } }
  source $::env(WAY_PLAN)
  puts "way plan: [llength $::wp_fixed] registers placed, [llength [concat {*}[lmap n [array names ::wp_ff] { set ::wp_ff($n) }]]] left to the placer"
} else {
  wp_find_rooms; foreach r $::wp_rooms { puts [format "way plan: room from x %.1f, y %.1f .. %.1f" {*}$r] }
  set moved 0; set snapped 0
  foreach i $::wp_fixed { $i setPlacementStatus PLACED }                                     ;# the legaliser may shift them
  foreach i [$::wp_block getInsts] {
    if {[wp_macro $i] || [$i isFixed]} { continue }
    lassign [wp_mid [$i getBBox]] x y; lassign [wp_room $x $y] r far
    if {$far > 0} {                                          ;# over a macro: into the nearest room, some um inside so that they do not pile up
      lassign [lindex $::wp_rooms $r] x0 lo hi; incr moved
      wp_put $i [expr {max($x, $x0 + ($moved * 0.618034 - int($moved * 0.618034)) * 4)}] [expr {min(max($y, $lo + 0.8 + $moved % 9 * 0.27), $hi - 1.1 - $moved % 9 * 0.27)}] PLACED
    }
  }
  foreach i [$::wp_block getInsts] {                         ;# the inverter behind a register belongs beside it, a register drives no long wire
    if {![string match *DFF* [[$i getMaster] getName]]} { continue }
    foreach t [$i getITerms] {
      if {![$t isOutputSignal] || [$t getNet] eq "NULL" || [[$t getNet] getITermCount] != 2} { continue }
      foreach o [[$t getNet] getITerms] {
        set j [$o getInst]; if {![$o isInputSignal] || ![regexp {^(INV|BUF)} [[$j getMaster] getName]]} { continue }
        lassign [wp_mid [$i getBBox]] x y; lassign [wp_mid [$j getBBox]] a b
        if {abs($x - $a) + abs($y - $b) > 5} { wp_put $j [expr {min($x + 0.6, $::wp_x1 - 0.6)}] [expr {$y - 0.135}] PLACED; incr snapped }
      }
    }
  }
  set ways 0; set reps 0
  foreach net [$::wp_block getNets] {
    if {[$net getSigType] in {POWER GROUND CLOCK} || [$net getName] in $::wp_skipped} { continue }
    if {[set k [wp_way $net]]} { incr ways; incr reps $k }
  }
  global_connect
  puts "way plan: $moved cells moved off the macros, $snapped inverters put beside their registers, $ways nets got $reps repeaters"
}
