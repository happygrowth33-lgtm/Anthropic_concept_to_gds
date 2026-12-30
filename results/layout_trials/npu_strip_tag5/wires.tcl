# Draw only on a separately loaded, previously checked outline trial.
source /tmp/tests/check.tcl
source /proj/flow/npu_strip_wires.tcl
sg_draw
set written 0
set paired 0
set empty 0
foreach net [$block getNets] {
  if {[$net getSigType] in {POWER GROUND}} {continue}
  set terminals [expr {[llength [$net getITerms]] + [llength [$net getBTerms]]}]
  if {$terminals < 2} {continue}
  if {$terminals != 2} {error "unexpected signal net fanout"}
  incr paired
  if {[$net getWire] ne "NULL"} {incr written} else {incr empty}
}
puts "PAIR_COUNTS total $paired with_wire $written no_wire $empty"
if {!$written || $paired != $written + $empty} {error "missing paths"}
write_db /tmp/trial/tag5_wires.odb
puts "TRIAL_WIRES_SAVED"
