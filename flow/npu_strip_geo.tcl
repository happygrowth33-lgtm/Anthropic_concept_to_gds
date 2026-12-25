# Shapes of npu_strip in nm: pins of the blocks and of the strip, wires as polylines
set ::sg_block [ord::get_db_block]; set ::sg_tech [ord::get_db_tech]
set ::sg_w [[$::sg_block getDieArea] xMax]; set ::sg_h [[$::sg_block getDieArea] yMax]
array set ::sg_half {M4 12 M5 12 M6 16 M7 16 M8 20}
proc sg_track {layer v} {                                ;# nearest track of the strip
  lassign [dict get {M4 {48 12} M5 {48 12} M6 {64 16} M7 {64 16} M8 {80 40}} $layer] p o
  return [expr {int(round(($v - $o) / double($p))) * $p + $o}]
}
proc sg_pin {t} {                                        ;# layer, box and centre of the pin of a block, where it stands in the strip
  set box [lindex [[lindex [[$t getMTerm] getMPins] 0] getGeometry] 0]
  set b [$t getBBox]; set r [list [$b xMin] [$b yMin] [$b xMax] [$b yMax]]
  return [list [[$box getTechLayer] getName] $r [expr {([lindex $r 0] + [lindex $r 2]) / 2}] [expr {([lindex $r 1] + [lindex $r 3]) / 2}]]
}
proc sg_port {b} {
  set box [lindex [[lindex [$b getBPins] 0] getBoxes] 0]; set r [list [$box xMin] [$box yMin] [$box xMax] [$box yMax]]
  return [list [[$box getTechLayer] getName] $r [expr {([lindex $r 0] + [lindex $r 2]) / 2}] [expr {([lindex $r 1] + [lindex $r 3]) / 2}]]
}
proc sg_put_port {b layer r} {
  foreach old [$b getBPins] { odb::dbBPin_destroy $old }
  set p [odb::dbBPin_create $b]; odb::dbBox_create $p [$::sg_tech findLayer $layer] {*}$r; $p setPlacementStatus FIRM
}
