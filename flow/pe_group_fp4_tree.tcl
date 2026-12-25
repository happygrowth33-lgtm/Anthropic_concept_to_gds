# Clock tree of the group by hand (PRE_CTS_TCL): four lanes of eight row macros, whose clock pins stand above each other at the left
# edge of a lane, 92.88 um apart. The tool's own tree left 96 ps between two neighbouring rows and edges of 220 ps at their pins (fast
# corner, hold -13 ps). Here every row gets the clock over the same number of buffers and the same lengths of wire:
#   lane root (middle) -> half way -> 1/4 and 3/4 -> between two pairs of rows -> between two rows -> one buffer beside each clock pin
# All cells stand in the channel to the left of the lane. The trunk goes from the clock pin through the channels of lanes 0 to 3; a
# lane that is nearer to the pin gets TRUNK_PAD buffers more for every channel that it does not need.
proc grp_buf {name master x y in} {
  set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]; set y0 [[$block getCoreArea] yMin]
  set i [odb::dbInst_create $block $master $name]
  $i setLocation [expr {int(round($x / 0.054)) * 54 * $u / 1000}] [expr {int(round(($y * $u - $y0) / 270.0)) * 270 + $y0}]
  $i setPlacementStatus PLACED
  [$i findITerm A] connect $in
  set n [odb::dbNet_create $block ${name}_n]; $n setSigType CLOCK; [$i findITerm Y] connect $n
  incr ::grp_count; return $n
}
proc grp_tree {} {
  set block [ord::get_db_block]; set db [ord::get_db]; set u [expr {double([$block getDbUnitsPerMicron])}]
  set big [$db findMaster BUFx24_ASAP7_75t_R]; set mid [$db findMaster BUFx16f_ASAP7_75t_R]; set leaf [$db findMaster BUFx12f_ASAP7_75t_R]
  set clk [$block findNet clk]; set pad [expr {[info exists ::env(TRUNK_PAD)] ? $::env(TRUNK_PAD) : 3}]; set ::grp_count 0
  array set pin {}; set regs {}
  foreach it [$clk getITerms] {
    set i [$it getInst]
    if {[$i isBlock]} { regexp {lane\D*(\d+).*row\D*(\d+)} [$i getName] -> p t; set pin($p,$t) $it } else { lappend regs $it }
  }
  set yt {}; for {set t 0} {$t < 8} {incr t} { set b [$pin(0,$t) getBBox]; lappend yt [expr {([$b yMin] + [$b yMax]) / 2 / $u}] }
  set mean {{a b} { expr {($a + $b) / 2} }}
  set ymid [apply $mean [lindex $yt 0] [lindex $yt 7]]
  set b [[lindex [$clk getBTerms] 0] getBBox]; set yclk [expr {([$b yMin] + [$b yMax]) / 2 / $u}]
  set net [grp_buf ck_root $big 1.6 $yclk $clk]
  # trunk: from channel to channel at the height of the lane roots
  for {set p 0} {$p < 4} {incr p} {
    set x [expr {97.2 * $p + 1.4}]
    if {$p} { set net [grp_buf ck_trunk_$p $big $x [expr {$ymid - 1.5}] $net] }
    set n $net
    for {set k 0} {$k < (3 - $p) * $pad} {incr k} { set n [grp_buf ck_pad_${p}_$k $mid [expr {$x + 1.4 * ($k % 2)}] [expr {$ymid + 0.8 + 0.54 * $k}] $n] }
    set root [grp_buf ck_lane_$p $big $x $ymid $n]
    foreach side {0 1} {                       ;# 0: rows 0 to 3 (above), 1: rows 4 to 7
      set yh [apply $mean [lindex $yt [expr {4 * $side + 1}]] [lindex $yt [expr {4 * $side + 2}]]]
      set a [grp_buf ck_way_${p}_$side $big $x [apply $mean $ymid $yh] $root]
      set h [grp_buf ck_half_${p}_$side $big $x $yh $a]
      foreach pair {0 1} {
        set t0 [expr {4 * $side + 2 * $pair}]; set yq [apply $mean [lindex $yt $t0] [lindex $yt [expr {$t0 + 1}]]]
        set q [grp_buf ck_pair_${p}_${side}_$pair $mid $x $yq $h]
        foreach t [list $t0 [expr {$t0 + 1}]] {
          set l [grp_buf ck_leaf_${p}_$t $leaf [expr {$x + 1.6}] [lindex $yt $t] $q]
          $pin($p,$t) disconnect; $pin($p,$t) connect $l
          if {$p == 1 && $t == 3} { set l [grp_buf ck_leaf_regs $leaf [expr {$x + 1.6}] [expr {[lindex $yt $t] - 3}] $q]; foreach r $regs { $r disconnect; $r connect $l } }
        }
      }
    }
  }
  puts "clock tree by hand: $::grp_count buffers, [array size pin] macros, [llength $regs] registers"
}
grp_tree
global_connect
# the flow calls the tool's program next: nothing left to do for it
rename clock_tree_synthesis tool_clock_tree_synthesis
proc clock_tree_synthesis {args} { set_propagated_clock [all_clocks]; puts "clock_tree_synthesis: the tree is there already" }
