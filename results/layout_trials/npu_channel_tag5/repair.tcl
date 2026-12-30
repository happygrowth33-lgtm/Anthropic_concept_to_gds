# Draw the route plan only when all pin locations match the placement snapshot.
read_db /tmp/channel/place.odb
source /proj/flow/npu_channel_wires.tcl
set fd [open /tmp/channel/fix/plan.txt r]
set plan [dict create]
while {[gets $fd line] >= 0} {
  if {[llength $line]!=9 || [dict exists $plan [lindex $line 0]]} {error "invalid plan row $line"}
  dict set plan [lindex $line 0] [lrange $line 1 end]
}
close $fd
set count 0
set bridges 0
foreach net [$::sg_block getNets] {
  if {[$net getSigType] in {POWER GROUND}} {continue}
  set terms [$net getITerms]
  if {[llength $terms]!=2 || [llength [$net getBTerms]]} {continue}
  regsub -all {\\} [$net getName] {} key
  lassign [dict get $plan $key] layer ax ay bx by lo pivot hi
  dict unset plan $key
  lassign $terms a b
  if {[[$a getInst] getName] ne "u_strip"} {lassign [list $a $b] b a}
  lassign [sg_pin $a] la ra x y
  lassign [sg_pin $b] lb rb u v
  if {[list $la $x $y $lb $u $v] ne [list $layer $ax $ay $layer $bx $by]} {error "stale plan for $key"}
  set steps [list [list on $layer] [list at $ax $ay]]
  if {$lo} {
    if {$layer ne "M7" || $lo <= 6596160 || $hi >= 6598848 || $lo > $hi} {error "bad track $key"}
    lappend steps [list at $ax $lo] {up M6}
    if {$pivot} {
      if {$hi-$lo < 128 || $pivot != [sg_track M5 $pivot]} {error "bad bridge $key"}
      lappend steps [list at $pivot $lo] {up M5} [list at $pivot $hi] {up M6}
      incr bridges
    } elseif {$lo != $hi} {error "disconnected jog $key"}
    lappend steps [list at $bx $hi] {up M7}
  } elseif {$ax != $bx || $pivot || $hi} {error "bad straight path $key"}
  lappend steps [list at $bx $by]
  sg_path $net $steps
  incr count
}
if {[dict size $plan] || $count!=2230 || $bridges!=546} {error "unexpected path counts"}
check_placement -placeable -verbose
write_db /tmp/channel/fix/signals.odb
write_def /tmp/channel/fix/npu_channel_trial.def
puts "CHANNEL_REPAIRED $count paths $bridges bridges"
