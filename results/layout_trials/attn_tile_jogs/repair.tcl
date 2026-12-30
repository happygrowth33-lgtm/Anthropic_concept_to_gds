# Route only the offset M5 pairs in a private copy of the finished database.
read_db /work/results/asap7/attn_tile/base/6_final.odb
source /proj/flow/attn_tile_wires.tcl
set plans [dict create]
set fd [open /tmp/tile/plan.txt r]
while {[gets $fd line] >= 0} {
  if {[llength $line]!=8 || [dict exists $plans [lindex $line 0]]} {error "bad plan row $line"}
  dict set plans [lindex $line 0] [lrange $line 1 end]
}
close $fd
set count 0
foreach net [$::sg_block getNets] {
  if {[$net getSigType] in {POWER GROUND}} {continue}
  regsub -all {\\} [$net getName] {} key
  if {![dict exists $plans $key]} {continue}
  lassign [dict get $plans $key] ax ay bx by lo pivot hi
  dict unset plans $key
  set terms [$net getITerms]
  if {[llength $terms]!=2 || [llength [$net getBTerms]] || [$net getWire] eq "NULL"} {error "not a routed internal pair"}
  set ca [sg_pin [lindex $terms 0]]
  set cb [sg_pin [lindex $terms 1]]
  if {[lindex $ca 3]>[lindex $cb 3]} {lassign [list $ca $cb] cb ca}
  lassign $ca la ra x y
  lassign $cb lb rb u v
  if {[list $la $x $y $lb $u $v] ne [list M5 $ax $ay M5 $bx $by]} {error "stale plan $key"}
  if {abs($ax-$bx)!=48 || ($hi-$lo!=128 && $hi-$lo!=832) || $lo != [sg_track M6 $lo] || $hi != [sg_track M6 $hi] || $pivot != [sg_track M7 $pivot]} {error "track mismatch"}
  if {$lo-[lindex $ra 3]<300 || [lindex $rb 1]-$hi<300} {error "too near macro edge $key"}
  odb::dbWire_destroy [$net getWire]
  sg_path $net [list {on M5} [list at $ax $ay] [list at $ax $lo] {up M6} [list at $pivot $lo] {up M7} [list at $pivot $hi] {up M6} [list at $bx $hi] {up M5} [list at $bx $by]]
  incr count
}
if {[dict size $plans] || $count!=1264} {error "unexpected plan coverage"}
check_placement -placeable -verbose
write_db /tmp/tile/repair.odb
write_def /tmp/tile/repair.def
write_verilog /tmp/tile/repair.v
puts "TILE_REPAIR $count M5 pairs"
