# Extract only from the two routed channel databases. Both include the same PDN.
set mode $::env(CHANNEL_CASE)
switch -exact -- $mode {
  original {
    read_db /tmp/channel/place.odb
    source /proj/flow/npu_channel_wires.tcl
    sg_draw
  }
  repaired {
    read_db /tmp/channel/fix/signals.odb
  }
  default {error "unknown CHANNEL_CASE $mode"}
}
set block [ord::get_db_block]
if {[$block getName] ne "npu_channel"} {error "wrong block"}
set count 0
foreach n [$block getNets] {
  if {[$n getSigType] in {POWER GROUND}} {continue}
  if {[llength [$n getITerms]] == 2} {
    if {[llength [$n getBTerms]] || [$n getWire] eq "NULL"} {error "missing path [$n getName]"}
    incr count
  }
}
if {$count != 2230} {error "wrong path count $count"}
foreach rail {VDD VSS} {
  set s [$block findNet $rail]
  if {[llength [$s getITerms]]!=2 || ![llength [$s getSWires]]} {error "missing $rail"}
}
puts "CHANNEL_EXTRACTING $mode $count"
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef /work/$mode.spef
puts "CHANNEL_EXTRACTED $mode $count"
