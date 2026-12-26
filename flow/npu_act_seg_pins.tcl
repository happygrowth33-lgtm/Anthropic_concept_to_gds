# The wires along the strip enter and leave at the same x, so that segments on top of each other join by straight wires. Weights on their way
# to the middle on M7, all others on M5, over the memories; the write bus of a bank beside the gap from which its memories are written.
# The pins of a row face those of the FP4 tile.
set ::env(PINS) /tmp/npu_act_seg_pins.txt
set f [open $::env(PINS) w]
foreach side {top bottom} up {o i} dn {i o} {
  for {set p 0} {$p < 4} {incr p} { puts $f "$side M7 [expr {0.6 + 60.6 * $p}] [expr {61.0 + 60.6 * $p}] ul_v_$up\[$p\] ul_d_$up{4}@$p" }
  foreach b {0 1 2 3} { set xw($b) "xw_v_$dn\[$b\] xw_row_$dn{4}@$b xw_addr_$dn{4}@$b xw_data_$dn{4}@$b" }
  puts $f "$side M5   5.8 117.3 $xw(0) dl_v_$dn dl_d_$dn\[0:511\] um_$up dm_$dn\[0:95\] dl_d_$dn\[512:1023\] $xw(1)"
  puts $f "$side M5 125.9 237.5 $xw(2) dl_d_$dn\[1024:1535\] dm_$dn\[96:327\] dl_d_$dn\[1536:2047\] $xw(3)"
}
# toward npu_spine on M4: a block stands at a multiple of 0.432 um in the strip, which is one of M4's pitch but not of M6's
puts $f "left M4 365.0 380.0 rst_n grp clk"
# toward the tile, placed one by one below
puts $f "right M4 1.0 742.0 x_rdata x_re x_raddr"
close $f
set ::pw_grid 1                                                 ;# places of straps that stop above a memory or a block count, too (npu_edge_pins.tcl)
source /proj/flow/pins_window.tcl
set f [open /proj/flow/npu_act_seg_y.txt]
array unset ::taken
foreach line [split [read $f] "\n"] { if {[scan $line "%d %f" i y] == 2} { pw_put "x_rdata\[$i\]" right M4 $y; set ::taken([expr {round(($y - 0.012) / 0.048)}]) 1 } }
close $f
# The addresses of a row at its middle, each on the nearest track of M4 whose neighbours are free. The groups of the tile follow each other after
# 744.384 um, a multiple of the pitch of M4, and a wire may not bend within a layer.
for {set r 0} {$r < 8} {incr r} { for {set k 0} {$k < 13} {incr k} {
  set t0 [expr {round((0.432 + (7 - $r) * 92.88 + 45.9 + ($k - 6) * 0.64 - 0.012) / 0.048)}]
  foreach d {0 1 -1 2 -2 3 -3 4 -4 5 -5 6 -6} {
    set t [expr {$t0 + $d}]
    if {!([info exists ::taken([expr {$t - 1}])] || [info exists ::taken($t)] || [info exists ::taken([expr {$t + 1}])])} break
  }
  set ::taken($t) 1
  pw_put [expr {$k ? "x_raddr\[[expr {12 * $r + $k - 1}]\]" : "x_re\[$r\]"}] right M4 [expr {0.012 + 0.048 * $t}]
} }
