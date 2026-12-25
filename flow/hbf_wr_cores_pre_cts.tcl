# Work between the clock tree and the repair of the paths behind it. The flow has no hook there: this file (PRE_CTS_TCL) puts itself in front of
# the first placement after clock_tree_synthesis.
#
# 1. tree_near. The H tree gives each half of a region at least 40 % of the ends. Where the registers stand at one end of a long core, many of them hang
#    on the last buffer of an empty corner, over a wire of 100 to 400 um with repeaters (wire*), and are 100 to 350 ps late. All last
#    buffers of a tree have nearly the same delay, so every end may go to the nearest one that has room.
# 2. tree_split. The H tree stops as soon as a region has no more than 15 ends, however large it is: nets of 40 x 80 um without a repeater, edges of
#    300 ps. Such nets are cut into groups of 45 um (half the outline) and 12 ends, each with a buffer of its own in its middle.
# 3. tree_ties. The program copies clock gates, one per cluster of registers. The test inputs of all copies hang on the one tie cell of the original:
#    constant, but the slew counts as a violation. Every copy gets its own tie cell.
# 4. tree_io. The clock of the neighbours (io) is as late as the middle of our tree, as the sign-off assumes it.
proc tree_at {i} { set b [$i getBBox]; return [list [expr {([$b xMin] + [$b xMax]) / 2}] [expr {([$b yMin] + [$b yMax]) / 2}]] }
proc tree_out {i} { foreach t [$i getITerms] { if {[$t isOutputSignal]} { return [$t getNet] } } }
proc tree_near {} {
  set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]; set gone 0; set inner {^clkbuf_\d+_\d+_(?:_f|\d+)_(.+)$}
  # last buffers of each tree (memories and registers have one of their own): those with ends, directly or behind repeaters
  foreach i [$block getInsts] {
    if {![regexp $inner [$i getName] -> tree]} continue
    set net [tree_out $i]; set todo [list $net]; set wires {}; set mine {}
    while {[llength $todo]} {
      set todo [lassign $todo n]
      foreach t [$n getITerms] {
        if {[$t isOutputSignal]} continue
        set j [$t getInst]
        if {[regexp {^wire\d+$} [$j getName]]} { lappend wires $j; lappend todo [tree_out $j] } elseif {![regexp $inner [$j getName]]} { lappend mine [list $t {*}[tree_at $j]] }
      }
    }
    if {[llength $mine]} { lappend of($tree) [list $i $net $wires $mine] }
  }
  foreach tree [array names of] {
    if {[llength $of($tree)] < 2} continue
    set place {}; set nets {}; set ends {}; set k 0; array unset load
    foreach l $of($tree) {
      lassign $l i net wires mine; lappend place [tree_at $i]; lappend nets $net; set load($k) 0
      foreach m $mine { lappend ends [concat $m $k] }
      foreach j $wires { set n [tree_out $j]; foreach t [$n getITerms] { if {![$t isOutputSignal]} { $t disconnect; $t connect $net } }; odb::dbInst_destroy $j; odb::dbNet_destroy $n; incr gone }
      incr k
    }
    # those that win most choose first; an end that nobody nearer can take stays where it is. Not much more than the mean on any buffer
    set most [expr {max(10, int(ceil(1.6 * [llength $ends] / [llength $nets])))}]
    set list {}
    foreach e $ends {
      lassign $e t x y k; set near {}; set j 0
      foreach p $place { lappend near [list [expr {abs([lindex $p 0] - $x) + abs([lindex $p 1] - $y)}] $j]; incr j }
      set now [lindex $near $k 0]; set near [lrange [lsort -integer -index 0 $near] 0 11]
      lappend list [list [expr {$now - [lindex $near 0 0]}] $t $k $now $near]
    }
    set moved 0; set worst 0
    foreach e [lsort -integer -decreasing -index 0 $list] {
      lassign $e win t k now near; set to $k; set far $now
      foreach n $near { lassign $n d j; if {$d >= $now} break; if {$load($j) < $most} { set to $j; set far $d; break } }
      incr load($to); set worst [expr {max($worst, $far)}]
      if {$to != $k} { $t disconnect; $t connect [lindex $nets $to]; incr moved }
    }
    puts "tree_near $tree: [llength $nets] last buffers with [llength $ends] ends, $gone repeaters out, $moved ends moved, farthest [expr {$worst / $u}] um"
  }
}
proc tree_box {pins} {
  set xs {}; set ys {}
  foreach t $pins { set b [$t getBBox]; lappend xs [expr {([$b xMin]+[$b xMax])/2}]; lappend ys [expr {([$b yMin]+[$b yMax])/2}] }
  return [list [tcl::mathfunc::min {*}$xs] [tcl::mathfunc::min {*}$ys] [tcl::mathfunc::max {*}$xs] [tcl::mathfunc::max {*}$ys] $xs $ys]
}
# cut across the longer side at the widest gap in the middle half of the sinks, until every group is small
proc tree_groups {pins size} {
  lassign [tree_box $pins] x0 y0 x1 y1 xs ys
  set n [llength $pins]
  if {$n == 1 || ($n <= 12 && ($x1 - $x0) + ($y1 - $y0) <= $size)} { return [list $pins] }
  set c {}; foreach t $pins v [expr {$x1 - $x0 > $y1 - $y0 ? $xs : $ys}] { lappend c [list $v $t] }
  set c [lsort -integer -index 0 $c]; set best -1; set at 1
  for {set k [expr {max(1, $n / 4)}]} {$k <= max(1, $n - max(1, $n / 4))} {incr k} {
    set gap [expr {[lindex $c $k 0] - [lindex $c $k-1 0]}]; if {$gap > $best} { set best $gap; set at $k }
  }
  set g [lmap e $c {lindex $e 1}]
  return [concat [tree_groups [lrange $g 0 $at-1] $size] [tree_groups [lrange $g $at end] $size]]
}
proc tree_split {limit um cell} {
  set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]; set n 0
  for {set round 0} {$round < 3} {incr round} {
    estimate_parasitics -placement
    set todo {}
    foreach net [$block getNets] {
      if {[$net getSigType] ne "CLOCK"} continue
      set d [$net getFirstOutput]; if {$d eq "NULL"} continue
      set pins {}; set worst 0
      foreach t [$net getITerms] {
        if {$t eq $d} continue
        lappend pins $t; set worst [expr {max($worst, [get_property [get_pins [[$t getInst] getName]/[[$t getMTerm] getName]] slew_max])}]
      }
      if {$worst > $limit} { lappend todo [list $net $d $pins] }
    }
    if {![llength $todo]} break
    set k 0
    foreach e $todo {
      lassign $e net d pins
      lassign [tree_box [list $d]] dx dy
      foreach g [tree_groups $pins [expr {round($um * $u)}]] {
        lassign [tree_box $g] x0 y0 x1 y1
        # half way for a single end that is far away, else in the middle of the group; nothing for a group around the driver
        if {[llength $g] == 1} { set x [expr {($dx + $x0) / 2}]; set y [expr {($dy + $y0) / 2}] } else { set x [expr {($x0 + $x1) / 2}]; set y [expr {($y0 + $y1) / 2}] }
        # the loads that clock_tree_synthesis adds for balance may stand outside the core until they are placed
        set c [$block getCoreArea]; set x [expr {max([$c xMin], min($x, [$c xMax] - 2 * $u))}]; set y [expr {max([$c yMin], min($y, [$c yMax] - $u))}]
        if {abs($x - $dx) + abs($y - $dy) < 10 * $u} continue
        insert_buffer -net [get_nets [$net getName]] -load_pins [lmap t $g {get_pins [[$t getInst] getName]/[[$t getMTerm] getName]}] -buffer_cell $cell \
          -location [list [expr {double($x) / $u}] [expr {double($y) / $u}]] -buffer_name tree -net_name tree
        incr k
      }
    }
    puts "tree_split: round $round, [llength $todo] clock nets with more than $limit ps at their end, $k buffers more"
    incr n $k; if {!$k} break
  }
  foreach net [$block getNets] { if {[string match tree* [$net getName]]} { $net setSigType CLOCK } }
  puts "tree_split: $n buffers more"
}
proc tree_ties {} {
  set before [llength [[ord::get_db_block] getInsts]]; set tie TIELOx1_ASAP7_75t_R; set port L                     ;# the flow does not hand TIELO_CELL_AND_PORT to this step
  repair_tie_fanout -separation 0 [get_name [get_property [lindex [get_lib_cell $tie] 0] library]]/$tie/$port
  puts "tree_ties: [expr {[llength [[ord::get_db_block] getInsts]] - $before}] tie cells more"
}
proc tree_io {} {
  set v {}
  foreach i [[ord::get_db_block] getInsts] { if {[string match DFF* [[$i getMaster] getName]]} { lappend v [get_property [get_pins [$i getName]/CLK] arrival_max_rise] } }
  set v [lsort -real $v]; set l [format %.1f [expr {([lindex $v 0] + [lindex $v end]) / 2}]]
  puts "tree_io: registers [llength $v], clock after [lindex $v 0] to [lindex $v end] ps, median [lindex $v [expr {[llength $v] / 2}]]: io $l"
  set_clock_latency $l [get_clocks io]
}
proc tree_after {} { tree_near; tree_split 100 45 BUFx12f_ASAP7_75t_R; tree_ties; estimate_parasitics -placement; tree_io }
if {[llength [info commands detailed_placement_helper]] && ![llength [info commands tree_placement]]} {
  rename detailed_placement_helper tree_placement
  proc detailed_placement_helper {args} { if {![info exists ::tree_done]} { set ::tree_done 1; tree_after }; tree_placement {*}$args }
}
