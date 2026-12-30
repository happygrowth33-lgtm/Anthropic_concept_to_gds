read_db /tmp/tile/repair.odb
source /proj/flow/npu_strip_geo.tcl
check_placement -placeable -verbose
set wires 0
set external 0
set open 0
foreach net [$::sg_block getNets] {
  if {[$net getSigType] in {POWER GROUND}} {continue}
  set terms [$net getITerms]
  set ports [$net getBTerms]
  set w [$net getWire]
  if {[llength $terms]==2 && ![llength $ports] && $w ne "NULL"} {
    incr wires
  } elseif {[llength $terms]==1 && [llength $ports]==1 && $w eq "NULL"} {
    if {[sg_pin [lindex $terms 0]] ne [sg_port [lindex $ports 0]]} {error "detached port"}
    incr external
  } elseif {[llength $terms]==1 && ![llength $ports] && $w eq "NULL"} {
    if {[[[lindex $terms 0] getMTerm] getIoType] ne "OUTPUT"} {error "orphan input"}
    incr open
  } else {error "signal mismatch [$net getName]"}
}
if {$wires!=34987 || $external!=3099 || $open!=1572} {error "wrong counts"}
write_def /tmp/tile/reopened.def
puts "TILE_REOPENED $wires internal $external external $open unused"
