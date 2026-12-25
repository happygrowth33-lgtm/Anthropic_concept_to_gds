# After pdngen: every via between M7 and M8 gets the form that the deck wants (V7.M8.AUX.2: as high as the strap of M8 is wide), bars of
# 32 nm, one every 77 nm, as many as fit on the stripe of M7. pdngen itself only knows squares. Every net is written once more as a whole:
# taking single shapes out of a power net costs a search through all of them each time (as in hbf_die_pdn_post.tcl).
proc v7_bars {v} {                                          ;# the via with bars that takes the place of v
  foreach b [$v getBoxes] { set r([[$b getTechLayer] getName]) [list [expr {[$b xMax] - [$b xMin]}] [expr {[$b yMax] - [$b yMin]}]] }
  set w [lindex $r(M7) 0]; set h [lindex $r(M8) 1]; set k [expr {int(($w + 20) / 77)}]; set name v7_bars_${w}_$h
  if {[set n [[ord::get_db_block] findVia $name]] ne "NULL"} { return $n }
  set n [odb::dbVia_create [ord::get_db_block] $name]
  foreach l {M7 M8} { odb::dbBox_create $n [[ord::get_db_tech] findLayer $l] [expr {-$w / 2}] [expr {-$h / 2}] [expr {$w / 2}] [expr {$h / 2}] }
  for {set i 0} {$i < $k} {incr i} {
    set c [expr {77 * $i - 77 * ($k - 1) / 2}]
    odb::dbBox_create $n [[ord::get_db_tech] findLayer V7] [expr {$c - 16}] [expr {-$h / 2}] [expr {$c + 16}] [expr {$h / 2}]
  }
  puts "V7: M7 $r(M7), M8 $r(M8): $k bars"
  return $n
}
set v7_t0 [clock seconds]; set v7_n 0; array unset v7_new
foreach name {VDD VSS} {
  set net [[ord::get_db_block] findNet $name]
  foreach old [$net getSWires] {
    set new [odb::dbSWire_create $net [$old getWireType]]
    foreach box [$old getWires] {
      if {![$box isVia]} { odb::dbSBox_create $new [$box getTechLayer] [$box xMin] [$box yMin] [$box xMax] [$box yMax] [$box getWireShapeType]; continue }
      set via [$box getBlockVia]; if {$via eq "NULL"} { set via [$box getTechVia] }
      set key [$via getName]
      if {![info exists v7_new($key)]} { set v7_new($key) [expr {[[$via getBottomLayer] getName] eq "M7" ? [v7_bars $via] : ""}] }
      if {$v7_new($key) ne ""} { set via $v7_new($key); incr v7_n }
      odb::dbSBox_create $new $via {*}[$box getViaXY] [$box getWireShapeType]
    }
    odb::dbSWire_destroy $old
  }
}
puts "V7: $v7_n vias between M7 and M8 replaced by bars, [expr {[clock seconds] - $v7_t0}] s"
