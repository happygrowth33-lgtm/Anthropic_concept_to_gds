# Pins of the macros that belong to the die itself, from <block><PARAMS>.pins (lay/die/pinmap.py). These macros touch each other:
# no wire along an edge, the neighbour may have one there, too; only the wires of the pins cross it.
source /proj/flow/pins.tcl
set params [expr {[info exists ::env(PARAMS)] ? [string map {{ } {}} $::env(PARAMS)] : ""}]
set f [open "/proj/flow/$::env(DESIGN_NAME)$params.pins"]
set n 0
foreach line [split [read $f] "\n"] { if {[llength $line] == 4} { put {*}$line; incr n } }
close $f
foreach b [$::block getBTerms] { if {[$b getSigType] ni {POWER GROUND} && [llength [$b getBPins]] != 1} { error "[$b getName] has no place" } }
puts "$n pins"
set d [ord::microns_to_dbu 0.096]
set r [ord::microns_to_dbu $::right]; set t [ord::microns_to_dbu $::top]
foreach {name x0 y0 x1 y1} [list M2 0 0 $r $d  M4 0 0 $r $d  M6 0 0 $r $d  M2 0 [expr {$t - $d}] $r $t  M4 0 [expr {$t - $d}] $r $t  M6 0 [expr {$t - $d}] $r $t \
    M3 0 0 $d $t  M5 0 0 $d $t  M7 0 0 $d $t  M3 [expr {$r - $d}] 0 $r $t  M5 [expr {$r - $d}] 0 $r $t  M7 [expr {$r - $d}] 0 $r $t] {
  odb::dbObstruction_create $::block [[ord::get_db_tech] findLayer $name] $x0 $y0 $x1 $y1
}
