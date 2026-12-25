# After the clock tree of the flow (POST_CTS_TCL), two repairs that the flow does not do:
# 1. CTS copies clock gates, one per cluster of registers. The test inputs of all copies hang on the one tie cell of the original, a net of
#    100 um: constant, but its slew counts as a violation. A tie cell for each of them.
# 2. A buffer or gate of the tree with slow edges at its end (more than CLK_SLEW ps) is late, and its registers with it: the next
#    stronger cell of its kind. Not weaker ones elsewhere: only the late end of the skew is worked on.
proc post_cts_strength {name} { regsub {p} [regexp -inline {x[0-9]+(?:p[0-9]+)?} $name] {.} s; return [string range $s 1 end] }

proc post_cts {limit} {
  set block [ord::get_db_block]; set db [ord::get_db]
  lassign $::env(TIELO_CELL_AND_PORT) tie port
  set before [llength [$block getInsts]]
  repair_tie_fanout -separation 0 [get_name [get_property [lindex [get_lib_cell $tie] 0] library]]/$tie/$port
  # cells that may drive the tree, from weak to strong
  foreach {kind list} {
    BUF {BUFx2 BUFx3 BUFx4 BUFx5 BUFx8 BUFx10 BUFx12f BUFx16f BUFx24}
    ICG {ICGx1 ICGx2 ICGx2p67DC ICGx3 ICGx4 ICGx4DC ICGx5 ICGx5p33DC ICGx6p67DC ICGx8DC}
  } { set row($kind) [lmap c $list {set m [$db findMaster ${c}_ASAP7_75t_R]; if {$m eq "NULL"} continue; list ${c}_ASAP7_75t_R}] }
  set n 0
  for {set round 0} {$round < 4} {incr round} {
    estimate_parasitics -placement
    set todo {}
    foreach net [$block getNets] {
      if {[$net getSigType] ne "CLOCK"} continue
      set d [$net getFirstOutput]; if {$d eq "NULL"} continue
      set i [$d getInst]; set m [[$i getMaster] getName]
      if {![regexp {^(BUF|ICG)} $m -> kind]} continue
      set worst 0
      foreach t [$net getITerms] {
        if {$t eq $d} continue
        set p [get_pins [[$t getInst] getName]/[[$t getMTerm] getName]]
        set s [get_property $p slew_max]; if {$s > $worst} { set worst $s }
      }
      if {$worst > $limit} { lappend todo [list $worst $i $m $kind] }
    }
    set changed 0
    foreach x $todo {
      lassign $x worst i m kind
      set k [lsearch $row($kind) $m]; if {$k < 0 || $k + 1 >= [llength $row($kind)]} continue
      # two steps at once when it is far off
      set k [expr {min([llength $row($kind)] - 1, $k + ($worst > 1.5 * $limit ? 2 : 1))}]
      replace_cell [$i getName] [lindex $row($kind) $k]; incr changed; incr n
    }
    puts "post_cts: round $round, [llength $todo] drivers of the clock tree with more than $limit ps at their end, $changed made stronger"
    if {!$changed} break
  }
  puts "post_cts: [expr {[llength [$block getInsts]] - $before}] tie cells more, $n changes of drivers"
  detailed_placement
  check_placement -verbose
  estimate_parasitics -placement
}
post_cts [expr {[info exists ::env(CLK_SLEW)] ? $::env(CLK_SLEW) : 120}]
report_clock_skew
