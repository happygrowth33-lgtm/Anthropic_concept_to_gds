# After the straps: vias between M7 and M8 as bars; then the ports of the strip: each at the edge, straight on from the pin of the block that it
# belongs to. What npu_hbm_end shows at its right side goes down to the lower edge, in the free field below tile B; clock and reset have the
# shapes of the spine's own pins.
source /proj/flow/pdn_v7_bars.tcl
source /proj/flow/npu_strip_geo.tcl
array set ::sg_down {M5 252012 M7 252048}                ;# first place of the wires that go down
set sg_side {}
foreach b [$::sg_block getBTerms] {
  if {[$b getSigType] in {POWER GROUND}} { continue }
  set it [[$b getNet] getITerms]
  if {[llength $it] != 1} { error "port [$b getName]: [llength $it] pins of blocks" }
  lassign [sg_pin $it] l r x y; lassign $r x0 y0 x1 y1; set h $::sg_half($l); set from [[$it getInst] getName]
  if {[$b getName] in {clk rst_n}} { sg_put_port $b $l $r
  } elseif {$l in {M5 M7}} {
    if {$y > $::sg_h / 2} { sg_put_port $b $l [list $x0 [expr {$::sg_h - 84}] $x1 $::sg_h] } else { sg_put_port $b $l [list $x0 0 $x1 84] }
  } elseif {$from eq "u_end" && $x > 200000} { lappend sg_side [list $y $l $b]
  } elseif {$x < $::sg_w / 2} { sg_put_port $b $l [list 0 $y0 84 $y1]
  } else { sg_put_port $b $l [list [expr {$::sg_w - 84}] $y0 $::sg_w $y1] }
}
foreach s [lsort -integer -index 0 $sg_side] {
  lassign $s y l b; set v [expr {$l eq "M4" ? "M5" : "M7"}]; set x $::sg_down($v); incr ::sg_down($v) [expr {$l eq "M4" ? 96 : 128}]
  sg_put_port $b $v [list [expr {$x - $::sg_half($v)}] 0 [expr {$x + $::sg_half($v)}] 84]
}
puts "npu_strip: [llength [$::sg_block getBTerms]] ports, [llength $sg_side] of them led down beside npu_hbm_end"
