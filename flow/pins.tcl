# Pins at exact places for blocks that are made of hard macros: one routing track wide, 0.084 um
# into the block. place_pin does the same but takes minutes for thousands of pins.
set ::block [ord::get_db_block]
set ::right [ord::dbu_to_microns [[$::block getDieArea] xMax]]
set ::top   [ord::dbu_to_microns [[$::block getDieArea] yMax]]
proc put {name layer x y} {
  global right top
  set bterm [[ord::get_db_block] findBTerm $name]
  if {$bterm eq "NULL"} { error "no port $name" }
  foreach old [$bterm getBPins] { odb::dbBPin_destroy $old }
  set l [[ord::get_db_tech] findLayer $layer]
  set h [expr {[ord::dbu_to_microns [$l getWidth]] / 2}]
  if {$x <= 0}          { set r [list 0 [expr {$y - $h}] 0.084 [expr {$y + $h}]]
  } elseif {$x >= $right} { set r [list [expr {$right - 0.084}] [expr {$y - $h}] $right [expr {$y + $h}]]
  } elseif {$y <= 0}      { set r [list [expr {$x - $h}] 0 [expr {$x + $h}] 0.084]
  } else                  { set r [list [expr {$x - $h}] [expr {$top - 0.084}] [expr {$x + $h}] $top] }
  set pin [odb::dbBPin_create $bterm]
  odb::dbBox_create $pin $l {*}[lmap v $r { ord::microns_to_dbu [format %.3f $v] }]
  $pin setPlacementStatus FIRM
}
# Synthesis puts a buffer between a macro and a port of one bit. The macro drives the port itself, and
# at the edge of the block is no room for a cell.
proc drop_port_buffers {} {
  set names {}
  foreach bterm [[ord::get_db_block] getBTerms] {
    if {[$bterm getIoType] ne "OUTPUT"} { continue }
    foreach it [[$bterm getNet] getITerms] {
      set inst [$it getInst]
      if {[$it isOutputSignal] && [string match "BUF*" [[$inst getMaster] getName]]} { lappend names [$inst getName] }
    }
  }
  if {[llength $names]} { remove_buffers {*}$names }
  puts "[llength $names] buffers in front of ports removed"
}
# centre of the macro pin on the net of a port
proc opposite {bterm} {
  foreach it [[$bterm getNet] getITerms] {
    if {[[[$it getInst] getMaster] isBlock]} {
      set b [$it getBBox]
      return [list [expr {[ord::dbu_to_microns [expr {[$b xMin] + [$b xMax]}]] / 2}] [expr {[ord::dbu_to_microns [expr {[$b yMin] + [$b yMax]}]] / 2}]]
    }
  }
  error "no macro pin on [$bterm getName]"
}
# M5 tracks between a and b that no strap covers in the 10 um below the top edge
proc free_tracks {a b} {
  global top
  set straps {}
  foreach net [[ord::get_db_block] getNets] {
    foreach w [$net getSWires] { foreach box [$w getWires] {
      if {![$box isVia] && [[$box getTechLayer] getName] eq "M5" && [ord::dbu_to_microns [$box yMax]] > $top - 10} {
        lappend straps [ord::dbu_to_microns [$box xMin]] [ord::dbu_to_microns [$box xMax]]
      }
    } }
  }
  set free {}
  for {set i [expr {int($a / 0.048)}]} {$i * 0.048 < $b} {incr i} {
    set x [expr {0.012 + $i * 0.048}]; set ok 1
    foreach {l r} $straps { if {$x > $l - 0.05 && $x < $r + 0.05} { set ok 0; break } }
    if {$ok} { lappend free $x }
  }
  return $free
}
# n of them, evenly spread
proc tracks {a b n} {
  set free [free_tracks $a $b]
  if {[llength $free] < $n} { error "[llength $free] tracks for $n pins between $a and $b" }
  puts "[llength $free] free tracks for $n pins between $a and $b um"
  set out {}
  for {set k 0} {$k < $n} {incr k} { lappend out [lindex $free [expr {int($k * double([llength $free] - 1) / max(1, $n - 1))}]] }
  return $out
}
