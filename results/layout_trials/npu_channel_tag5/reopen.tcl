read_db /tmp/channel/fix/signals.odb
source /proj/flow/npu_strip_geo.tcl
check_placement -placeable -verbose
set count 0
set ports 0
set unused 0
foreach net [$::sg_block getNets] {
  if {[$net getSigType] in {POWER GROUND}} {continue}
  set wire [$net getWire]
  set terms [$net getITerms]
  set io [$net getBTerms]
  if {[llength $terms]==2 && ![llength $io]} {
    if {$wire eq "NULL"} {error "missing wire [$net getName]"}
    incr count
  } elseif {[llength $terms]==1 && $wire eq "NULL"} {
    if {[llength $io]==1} {
      if {[sg_pin [lindex $terms 0]] ne [sg_port [lindex $io 0]]} {error "detached pin"}
      incr ports
    } elseif {![llength $io] && [[[lindex $terms 0] getMTerm] getIoType] eq "OUTPUT"} {
      incr unused
    } else {error "unexpected terminal [$net getName]"}
  } else {error "unexpected signal [$net getName]"}
}
if {$count!=2230 || $ports!=11828 || $unused!=288} {error "unexpected terminal counts"}
write_def /tmp/channel/fix/reopen.def
puts "CHANNEL_REOPENED $count wires $ports external $unused unused"
