# Every external port of npu_channel is the pin of u_flash or u_strip that it belongs to.
source /proj/flow/npu_strip_geo.tcl
foreach b [$::sg_block getBTerms] {
  if {[$b getSigType] in {POWER GROUND}} { continue }
  set it [[$b getNet] getITerms]
  if {[llength $it] != 1} { error "port [$b getName]: [llength $it] pins of blocks" }
  lassign [sg_pin $it] l r
  sg_put_port $b $l $r
}
puts "npu_channel: [llength [$::sg_block getBTerms]] ports"
