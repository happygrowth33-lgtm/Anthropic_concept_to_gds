# Exact places for the pins of a block, made the same way on both sides of a gap, so that the wires between two blocks run straight.
# /proj/flow/pins/<block>.txt (or $::env(PINS)) has lines
#   <top|bottom|left|right> <layer> <from> <to> <port> <port> ...
# from, to: um from the lower left corner of the block, along x for top and bottom, along y for left and right. The first pin stands at
# `from`, the last one at `to`; from > to is allowed. A port is written as name (all bits, ascending), name[i], name[a:b] (bits a, a+1 .. b,
# or downwards if a > b) or as a pattern with * (ports by name, bits ascending). name{n} with n > 1 deals its bits out in n equal parts:
# name{4}@2 is the third quarter (port 2 of a signal [3:0][w-1:0]). The pins are spread evenly over the tracks of the window that no strap
# of the power grid covers. Every signal port must be named exactly once.
# Use in <block>.mk, after the power grid is made:   export IO_CONSTRAINTS =        export POST_PDN_TCL = /proj/flow/pins_window.tcl
set ::pw_block [ord::get_db_block]
set ::pw_die [$::pw_block getDieArea]
set ::pw_w [ord::dbu_to_microns [$::pw_die xMax]]
set ::pw_h [ord::dbu_to_microns [$::pw_die yMax]]
array set ::pw_pitch {M3 0.036 M4 0.048 M5 0.048 M6 0.064 M7 0.064}
array set ::pw_first {M3 0.009 M4 0.012 M5 0.012 M6 0.016 M7 0.016}

# Numbers of the tracks between a and b on this layer at this edge that no strap touches. A strap counts if it comes nearer than 3 um to the edge. With ::pw_grid
# set every place of the regular grid of metal 5 counts as well (pairs 0.096 um apart, M5_OFFSET and M5_PITCH as in pdn.tcl): a strap that stops above a memory or
# a block goes on in the neighbour, and both have to count the same free tracks. Straps that the tool adds in narrow gaps between blocks reach no edge: not counted.
proc pw_free {side layer a b} {
  set p $::pw_pitch($layer); set o $::pw_first($layer)
  set lo [expr {int(ceil((min($a, $b) - $o) / $p - 1e-6))}]; set hi [expr {int(floor((max($a, $b) - $o) / $p + 1e-6))}]
  set half [expr {[ord::dbu_to_microns [[[ord::get_db_tech] findLayer $layer] getWidth]] / 2}]
  set room [expr {$half + ($layer in {M6 M7} ? 0.040 : 0.024)}]
  if {[info exists ::pw_grid] && $layer eq "M5" && $side in {top bottom}} {
    for {set x [expr {[ord::dbu_to_microns [[$::pw_block getCoreArea] xMin]] + $::env(M5_OFFSET)}]} {$x < $::pw_w} {set x [expr {$x + $::env(M5_PITCH)}]} {
      foreach c [list $x [expr {$x + 0.096}]] {
        for {set i [expr {int(ceil(($c - 0.012 - $room - $o) / $p + 1e-6))}]} {$o + $i * $p < $c + 0.012 + $room - 1e-6} {incr i} { set strap($i) 1 }
      }
    }
  }
  foreach net [$::pw_block getNets] {
    if {!([$net getSigType] in {POWER GROUND})} { continue }
    foreach w [$net getSWires] { foreach box [$w getWires] {
      if {[$box isVia] || [[$box getTechLayer] getName] ne $layer} { continue }
      lassign [lmap v [list [$box xMin] [$box yMin] [$box xMax] [$box yMax]] { ord::dbu_to_microns $v }] x0 y0 x1 y1
      switch $side { top { set hit [expr {$y1 > $::pw_h - 3}] } bottom { set hit [expr {$y0 < 3}] } left { set hit [expr {$x0 < 3}] } right { set hit [expr {$x1 > $::pw_w - 3}] } }
      if {!$hit} { continue }
      if {$side in {top bottom}} { set l $x0; set r $x1 } else { set l $y0; set r $y1 }
      for {set i [expr {int(ceil(($l - $room - $o) / $p + 1e-6))}]} {$o + $i * $p < $r + $room - 1e-6} {incr i} { set strap($i) 1 }
    } }
  }
  set out {}
  for {set i $lo} {$i <= $hi} {incr i} { if {![info exists strap($i)]} { lappend out $i } }
  return $out
}

proc pw_put {name side layer at} {
  set bterm [$::pw_block findBTerm $name]
  foreach old [$bterm getBPins] { odb::dbBPin_destroy $old }
  set l [[ord::get_db_tech] findLayer $layer]; set h [expr {[ord::dbu_to_microns [$l getWidth]] / 2}]; set d 0.084
  switch $side {
    top    { set r [list [expr {$at - $h}] [expr {$::pw_h - $d}] [expr {$at + $h}] $::pw_h] }
    bottom { set r [list [expr {$at - $h}] 0 [expr {$at + $h}] $d] }
    left   { set r [list 0 [expr {$at - $h}] $d [expr {$at + $h}]] }
    right  { set r [list [expr {$::pw_w - $d}] [expr {$at - $h}] $::pw_w [expr {$at + $h}]] }
  }
  set pin [odb::dbBPin_create $bterm]
  odb::dbBox_create $pin $l {*}[lmap v $r { ord::microns_to_dbu [format %.3f $v] }]
  $pin setPlacementStatus FIRM
}

# all signal ports: base name -> sorted list of indices ("" for a port without index)
foreach b [$::pw_block getBTerms] {
  if {[$b getSigType] in {POWER GROUND}} { continue }
  set n [string map {\\ {}} [$b getName]]
  if {[regexp {^(.*)\[(\d+)\]$} $n -> base i]} { lappend ::pw_bits($base) $i } else { set ::pw_bits($n) {{}} }
}
foreach n [array names ::pw_bits] { if {$::pw_bits($n) ne {{}}} { set ::pw_bits($n) [lsort -integer $::pw_bits($n)] } }

proc pw_ports {what} {
  set part 0; set of 1; set idx {}
  if {[regexp {^(.*)\{(\d+)\}@(\d+)$} $what -> what of part]} {}
  if {[regexp {^([^\[]+)\[(\d+)(?::(\d+))?\]$} $what -> what a b]} {
    if {$b eq ""} { set idx [list $a] } elseif {$a <= $b} { for {set i $a} {$i <= $b} {incr i} { lappend idx $i } } else { for {set i $a} {$i >= $b} {incr i -1} { lappend idx $i } }
  }
  set out {}
  foreach n [lsort -dictionary [array names ::pw_bits $what]] {
    set bits [expr {$idx ne {} ? $idx : $::pw_bits($n)}]
    if {$of > 1} { set k [expr {[llength $bits] / $of}]; set bits [lrange $bits [expr {$part * $k}] [expr {($part + 1) * $k - 1}]] }
    foreach i $bits { lappend out [expr {$i eq "" ? $n : "$n\[$i\]"}] }
  }
  if {![llength $out]} { error "no port for $what" }
  return $out
}

set f [open [expr {[info exists ::env(PINS)] ? $::env(PINS) : "/proj/flow/pins/$::env(BLOCK).txt"}]]; set pw_lines [split [read $f] "\n"]; close $f
array unset ::pw_seen
foreach line $pw_lines {
  set w [regexp -all -inline {\S+} [regsub {#.*} $line ""]]
  if {![llength $w]} { continue }
  lassign $w side layer a b
  if {!($side in {top bottom left right}) || ![string is double -strict $a] || ![string is double -strict $b]} { error "not a window: $line" }
  set names {}
  foreach p [lrange $w 4 end] { lappend names {*}[pw_ports $p] }
  set free [pw_free $side $layer $a $b]
  if {$a > $b} { set free [lreverse $free] }
  set n [llength $names]; set m [llength $free]
  if {$m < $n} { error "$side $layer $a..$b: $m tracks for $n pins" }
  for {set k 0} {$k < $n} {incr k} {
    set name [lindex $names $k]
    if {[info exists ::pw_seen($name)]} { error "$name is named twice" }
    set ::pw_seen($name) 1
    set t [lindex $free [expr {$n > 1 ? int($k * double($m - 1) / ($n - 1)) : $m / 2}]]
    pw_put $name $side $layer [expr {$::pw_first($layer) + $t * $::pw_pitch($layer)}]
  }
  puts [format "pins: %-6s %s %8.3f .. %8.3f um: %5d pins on %5d free tracks (%.0f %%)" $side $layer $a $b $n $m [expr {100.0 * $n / $m}]]
}
set pw_left {}
foreach n [array names ::pw_bits] { foreach i $::pw_bits($n) { set name [expr {$i eq "" ? $n : "$n\[$i\]"}]; if {![info exists ::pw_seen($name)]} { lappend pw_left $name } } }
if {[llength $pw_left]} { error "[llength $pw_left] ports without a place: [lrange [lsort -dictionary $pw_left] 0 19]" }
