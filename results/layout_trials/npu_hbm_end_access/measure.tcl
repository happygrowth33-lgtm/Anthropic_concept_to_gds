# Read either clock-tree placement without changing its instance locations.
read_db $::env(INPUT_ODB)
set block [ord::get_db_block]
if {[$block getName] ne "npu_hbm_end"} {error "unexpected block"}
proc rect {bbox} {return [list [$bbox xMin] [$bbox yMin] [$bbox xMax] [$bbox yMax]]}
puts "DBU [$block getDbUnitsPerMicron]"
puts "DIE [rect [$block getDieArea]]"
foreach inst [$block getInsts] {
  set master [$inst getMaster]
  if {[$master isBlock]} {
    puts "SRAM [$inst getName] [$master getName] [$inst getOrient] [rect [$inst getBBox]]"
  } else {puts "CELL [rect [$inst getBBox]]"}
}
set np 0
foreach pin [$block getBTerms] {
  foreach p [$pin getBPins] {
    foreach shape [$p getBoxes] {
      puts "IO [$pin getName] [[$shape getTechLayer] getName] [rect $shape]"
    }
  }
  incr np
}
puts "PORTS $np"
check_placement -placeable -verbose
puts "PLACEMENT_OK"
# Net HPWL computed from the same pin-centre definition in both snapshots.
foreach net [$block getNets] {
  if {[$net getSigType] ne "SIGNAL"} continue
  set xx {};set yy {};set macros 0;set east 0
  foreach pin [$net getBTerms] {
    set box [$pin getBBox]
    if {[$box xMax]==243648} {set east 1}
    lappend xx [expr {([$box xMin]+[$box xMax])/2}]
    lappend yy [expr {([$box yMin]+[$box yMax])/2}]
  }
  foreach pin [$net getITerms] {
    lassign [$pin getAvgXY] ok x y
    if {!$ok} {error "no location on [$net getName]"}
    lappend xx $x; lappend yy $y
    if {[[[$pin getInst] getMaster] isBlock]} {set macros 1}
  }
  if {[llength $xx]<2} continue
  set dx [expr {[tcl::mathfunc::max {*}$xx]-[tcl::mathfunc::min {*}$xx]}]
  set dy [expr {[tcl::mathfunc::max {*}$yy]-[tcl::mathfunc::min {*}$yy]}]
  puts "WIRE $east $macros $dx $dy"
}
puts "DONE"
