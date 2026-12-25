# After pdngen: between two vias it closes the small piece of M4 with a square of 46 nm (type DRCFILL). The deck wants M4 exactly as
# high as the via in it (V3.M4.AUX.2), so the same area goes along the direction of the layer instead: 24 x 84 nm.
# Taking single shapes out of a power net costs a search through all of them each time (an hour in a large block), so every net is
# written once more and the old wire goes away as a whole.
set u [[ord::get_db_block] getDbUnitsPerMicron]; set dx [expr {int(0.042 * $u)}]; set dy [expr {int(0.012 * $u)}]
set t0 [clock seconds]; set n 0
foreach name {VDD VSS} {
  set net [[ord::get_db_block] findNet $name]
  foreach old [$net getSWires] {
    set new [odb::dbSWire_create $net [$old getWireType]]
    foreach box [$old getWires] {
      if {[$box isVia]} {
        set via [$box getBlockVia]; if {$via eq "NULL"} { set via [$box getTechVia] }
        odb::dbSBox_create $new $via {*}[$box getViaXY] [$box getWireShapeType]
      } else {
        set layer [$box getTechLayer]; set type [$box getWireShapeType]; set at [list [$box xMin] [$box yMin] [$box xMax] [$box yMax]]
        if {$type eq "DRCFILL" && [$layer getName] eq "M4"} {
          set x [expr {([lindex $at 0] + [lindex $at 2]) / 2}]; set y [expr {([lindex $at 1] + [lindex $at 3]) / 2}]; incr n
          set at [list [expr {$x - $dx}] [expr {$y - $dy}] [expr {$x + $dx}] [expr {$y + $dy}]]
        }
        odb::dbSBox_create $new $layer {*}$at $type
      }
    }
    odb::dbSWire_destroy $old
  }
}
puts "power grid: $n pieces of M4 along their direction, [expr {[clock seconds] - $t0}] s"
