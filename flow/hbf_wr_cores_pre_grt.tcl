# PRE_GLOBAL_ROUTE_TCL of the level-2 cores: good edges at the output pins. The repair of the slews looks at pins of cells only, so a long wire to a pin of the block got no
# repeater and no report said so (found by read, port_buffers.tcl; hbf_dat: 35 pins fw_data over the 320 ps of the library, the worst 741, 2,376 of 2,890 over 160 with 30 fF).
# Every weak driver of a pin gets stronger; a pin whose driver stands far away gets a repeater near it, or its buffer moves there if it has one that drives nothing else.
# A pin beside a memory finds no place at its side: the repeater goes above or below that memory, on the side of the driver, and only where the way is long: these
# channels are full (538 new cells in them moved others by 54 um and cost 80 ps of set-up). What the wires to the new places need, the repair behind the global routing does.
proc pins_near {{far 90} {over 150}} {
  set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]; set core [$block getCoreArea]; set h 270; set mem {}; set n 0
  foreach c {BUFx12f BUFx8 INVx5} { set lib($c) [[ord::get_db] findMaster ${c}_ASAP7_75t_R] }
  array set k {strong 0 new 0 moved 0 beside 0}
  foreach i [$block getInsts] { if {[[$i getMaster] isBlock]} { lappend mem [$i getBBox] } }
  foreach port [$block getBTerms] {
    if {[$port getIoType] ne "OUTPUT" || [string match ck_* [$port getName]] || [set net [$port getNet]] eq "NULL" || [$net getSigType] eq "CLOCK" || [set from [$net getFirstOutput]] eq "NULL"} { continue }
    set d [$from getInst]; set m [[$d getMaster] getName]; if {[[$d getMaster] isBlock]} { continue }
    if {[regexp {^INVx[1-4]_} $m]} { $d swapMaster $lib(INVx5); incr k(strong) } elseif {[regexp {^BUFx[2-6]f?_} $m]} { $d swapMaster $lib(BUFx8); incr k(strong) }
    set b [[lindex [$port getBPins] 0] getBBox]; set x [expr {([$b xMin] + [$b xMax]) / 2}]; set y [expr {([$b yMin] + [$b yMax]) / 2}]
    set b [$d getBBox]; set dx [expr {([$b xMin] + [$b xMax]) / 2}]; set dy [expr {([$b yMin] + [$b yMax]) / 2}]; set way [expr {(abs($x - $dx) + abs($y - $dy)) / $u}]
    if {$way < $far} { continue }
    foreach b $mem {
      if {$x + 5 * $h < [$b xMin] || $x > [$b xMax] + 5 * $h || $y + 2 * $h < [$b yMin] || $y > [$b yMax] + 2 * $h} { continue }
      set y [expr {$dy > ([$b yMin] + [$b yMax]) / 2 ? [$b yMax] + (2 + $n % 24) * $h : [$b yMin] - (3 + $n % 24) * $h}]; incr n; incr k(beside); if {$way < $over} { set way 0 }; break
    }
    if {!$way} { continue }
    if {[string match BUFx* $m] && [llength [$net getITerms]] == 1} { set i $d; $i swapMaster $lib(BUFx12f); incr k(moved) } else {
      set i [odb::dbInst_create $block $lib(BUFx12f) pb_$k(new)]; set to [odb::dbNet_create $block pb_n$k(new)]; incr k(new)
      foreach t [$net getITerms] { $t disconnect; $t connect $to }                                                       ;# the port keeps its net and its name
      [$i findITerm A] connect $to; [$i findITerm Y] connect $net
    }
    set x [expr {max([$core xMin], min($x, [$core xMax] - [[$i getMaster] getWidth]))}]; set y [expr {max([$core yMin], min($y, [$core yMax] - $h))}]
    $i setLocation [expr {$x / 54 * 54}] [expr {$y / $h * $h}]; $i setPlacementStatus PLACED
  }
  global_connect
  puts "pins_near: $k(strong) weak drivers of output pins stronger, $k(new) new repeaters, $k(moved) buffers moved to their pin; $k(beside) far pins beside a memory"
  detailed_placement_helper -quiet
}
pins_near
