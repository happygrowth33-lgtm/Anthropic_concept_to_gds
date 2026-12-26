# After pdngen with pdn.tcl; config.mk puts it in front of what the block itself wants to do then (AFTER_PDN_TCL, e.g. pins_window.tcl).
# Between two vias pdngen closes the small piece of M4 with a square of 46 nm (type DRCFILL). The deck wants M4 exactly as high as the via in
# it (V3.M4.AUX.2), so the same area goes along the direction of the layer: 24 x 84 nm. Method of `die` (hbf_die_pdn_post.tcl): taking
# single shapes out of a power net costs a search through all of them each time, so every net is written once more as a whole.
set u [[ord::get_db_block] getDbUnitsPerMicron]; set dx [expr {int(0.042 * $u)}]; set dy [expr {int(0.012 * $u)}]; set t0 [clock seconds]; set n 0
foreach name {VDD VSS} {
  set net [[ord::get_db_block] findNet $name]
  foreach old [$net getSWires] {
    set new [odb::dbSWire_create $net [$old getWireType]]
    foreach box [$old getWires] {
      set type [$box getWireShapeType]
      if {[$box isVia]} {
        set via [$box getBlockVia]; if {$via eq "NULL"} { set via [$box getTechVia] }
        odb::dbSBox_create $new $via {*}[$box getViaXY] $type; continue
      }
      set layer [$box getTechLayer]; set at [list [$box xMin] [$box yMin] [$box xMax] [$box yMax]]
      if {$type eq "DRCFILL" && [$layer getName] eq "M4"} {
        lassign $at a b c d; set x [expr {($a + $c) / 2}]; set y [expr {($b + $d) / 2}]; incr n
        set at [list [expr {$x - $dx}] [expr {$y - $dy}] [expr {$x + $dx}] [expr {$y + $dy}]]
      }
      odb::dbSBox_create $new $layer {*}$at $type
    }
    odb::dbSWire_destroy $old
  }
}
puts "power grid: $n pieces of M4 along their direction, [expr {[clock seconds] - $t0}] s"
if {[file exists /proj/flow/strap_ends.tcl]} { source /proj/flow/strap_ends.tcl; puts "power grid: [strap_ends] straps of M5 made 12 nm longer behind a strap of M6" }
foreach f [expr {[info exists ::env(AFTER_PDN_TCL)] ? $::env(AFTER_PDN_TCL) : ""}] { source $f }
