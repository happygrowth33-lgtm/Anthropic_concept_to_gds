# After the straps: vias between M7 and M8 as bars; then the ports of the tile: every one is the pin of the block that it belongs to (the head at
# the right edge and below, clock and reset at the trunk above).
source /proj/flow/pdn_v7_bars.tcl
source /proj/flow/attn_tile_power.tcl
source /proj/flow/npu_strip_geo.tcl
foreach b [$::sg_block getBTerms] {
  if {[$b getSigType] in {POWER GROUND}} { continue }
  set it [[$b getNet] getITerms]; if {[llength $it] != 1} { error "port [$b getName]: [llength $it] pins of blocks" }
  lassign [sg_pin $it] l r; sg_put_port $b $l $r
}
puts "attn_tile: [llength [$::sg_block getBTerms]] ports"
