# Pins of a block at exact places: /proj/flow/<block>_put.txt has lines "<port> <layer> <x0> <y0> <x1> <y1>", um. Every signal port exactly once.
set f [open /proj/flow/$::env(DESIGN_NAME)_put.txt]; set pp_all [split [read $f] "\n"]; close $f; set pp_n 0
foreach l $pp_all {
  if {[llength $l] != 6 || [string index $l 0] eq "#"} { continue }
  set b [[ord::get_db_block] findBTerm [lindex $l 0]]; if {$b eq "NULL"} { error "no port [lindex $l 0]" }
  if {[llength [$b getBPins]]} { error "port [lindex $l 0] twice" }
  set p [odb::dbBPin_create $b]; odb::dbBox_create $p [[ord::get_db_tech] findLayer [lindex $l 1]] {*}[lmap v [lrange $l 2 5] { ord::microns_to_dbu $v }]
  $p setPlacementStatus FIRM; incr pp_n
}
foreach b [[ord::get_db_block] getBTerms] { if {!([$b getSigType] in {POWER GROUND}) && ![llength [$b getBPins]]} { error "no place for port [$b getName]" } }
puts "pins: $pp_n places"
