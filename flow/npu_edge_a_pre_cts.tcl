# npu_edge_a: wraps hbf_wr_cores_pre_cts.tcl:
# - Use larger tree_split threshold/span (140 ps, 80 um, BUFx16f) to limit excess buffering across the 642 um wide die.
# - Re-parent outlier late RAM clock pins (> 380 ps) that TritonCTS grouped into distant overflow clusters (lane[3].col[3] and u_res.col[13..14]).
# - Allow up to 80% hold buffers because all 2,048 f_d[2047:0] inputs feed RAM wdata directly (24.3% utilization).
source /proj/flow/hbf_wr_cores_pre_cts.tcl

proc tree_fix_rams {} {
  set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]
  set core [$block getCoreArea]
  set cx0 [$core xMin]; set cy0 [$core yMin]
  set cx1 [expr {[$core xMax] - 2 * $u}]; set cy1 [expr {[$core yMax] - $u}]
  estimate_parasitics -placement
  set leafs {}; set l2s {}; set late {}
  foreach inst [$block getInsts] {
    set nm [$inst getName]
    if {[regexp {^clkbuf_leaf_\d+_clk$} $nm]} {
      set net [tree_out $inst]; if {$net eq "NULL" || $net eq ""} continue
      set drv [$net getFirstOutput]; if {$drv eq "NULL"} continue
      set pin [get_pins [[$drv getInst] getName]/[[$drv getMTerm] getName]]
      set arr [get_property $pin arrival_max_rise]
      if {$arr ne "" && $arr ne "NA" && $arr <= 340.0} {
        lappend leafs [list $net $arr {*}[tree_at $inst] $nm]
      }
    } elseif {[regexp {^clkbuf_2_.*_clk$} $nm]} {
      set net [tree_out $inst]; if {$net eq "NULL" || $net eq ""} continue
      set drv [$net getFirstOutput]; if {$drv eq "NULL"} continue
      set pin [get_pins [[$drv getInst] getName]/[[$drv getMTerm] getName]]
      set arr [get_property $pin arrival_max_rise]
      if {$arr ne "" && $arr ne "NA"} {
        lappend l2s [list $net $arr {*}[tree_at $inst] $nm]
      }
    }
    if {[string match *u_ram $nm]} {
      foreach it [$inst getITerms] {
        if {[$it getMTerm] ne "NULL" && [[$it getMTerm] getName] eq "clk"} {
          set pin [get_pins ${nm}/clk]
          set arr [get_property $pin arrival_max_rise]
          if {$arr ne "" && $arr ne "NA" && $arr > 380.0} {
            set b [$it getBBox]
            set px [expr {([$b xMin] + [$b xMax]) / 2}]
            set py [expr {([$b yMin] + [$b yMax]) / 2}]
            lappend late [list $it $nm/clk $arr $px $py]
          }
        }
      }
    }
  }
  puts "tree_fix_rams: [llength $leafs] leaf bufs (<=340ps), [llength $l2s] L2 bufs, [llength $late] late RAM clk pins (>380ps)"
  if {![llength $late]} return
  set ungrouped {}; set moved {}
  foreach r $late {
    lassign $r it full arr px py
    set best_d [expr {60 * $u + 1}]; set best {}
    foreach lf $leafs {
      lassign $lf lnet larr lx ly lnm
      set d [expr {abs($lx - $px) + abs($ly - $py)}]
      if {$d < $best_d} { set best_d $d; set best $lf }
    }
    if {[llength $best]} {
      lassign $best lnet larr lx ly lnm
      $it disconnect; $it connect $lnet
      puts [format "tree_fix_rams: %s (was %.1f ps) -> leaf %s (drv %.1f ps, dist %.1f um)" $full $arr $lnm $larr [expr {double($best_d)/$u}]]
      lappend moved [list $full $arr]
    } else {
      lappend ungrouped $r
    }
  }
  # Give each remaining late RAM its own BUFx24 from the nearest L2 buffer so wire RC and pin cap stay low
  set k 0
  foreach r $ungrouped {
    set grp [list $r]
    lassign $r _ _ _ sx sy
    if {![llength $l2s]} { puts "tree_fix_rams: no L2 buffers found!"; break }
    set best_d 1000000000; set best {}
    foreach b2 $l2s {
      lassign $b2 bnet barr bx by bnm
      set d [expr {abs($bx - $sx) + abs($by - $sy)}]
      if {$d < $best_d} { set best_d $d; set best $b2 }
    }
    lassign $best bnet barr bx by bnm
    set mx [expr {max($cx0, min($cx1, ($bx + $sx) / 2))}]
    set my [expr {max($cy0, min($cy1, ($by + $sy) / 2))}]
    set lpins {}
    foreach g $grp {
      lassign $g it full arr _ _
      $it disconnect; $it connect $bnet
      lappend lpins [get_pins $full]
      lappend moved [list $full $arr]
    }
    set bname "tree_ram_${k}"
    set nname "tree_ram_net_${k}"
    incr k
    estimate_parasitics -placement
    insert_buffer -load_pins $lpins -buffer_cell BUFx24_ASAP7_75t_R \
      -location [list [expr {double($mx)/$u}] [expr {double($my)/$u}]] -buffer_name $bname -net_name $nname
    set dbn [$block findNet $nname]
    if {$dbn ne "NULL" && $dbn ne ""} { $dbn setSigType CLOCK }
    puts [format "tree_fix_rams: RAM %s -> new %s (BUFx24) from %s (drv %.1f ps, dist %.1f um) at (%.1f, %.1f)" \
      [lindex $grp 0 1] $nname $bnm $barr [expr {double($best_d)/$u}] [expr {double($mx)/$u}] [expr {double($my)/$u}]]
  }
  estimate_parasitics -placement
  foreach m $moved {
    lassign $m full old_arr
    set new_arr [get_property [get_pins $full] arrival_max_rise]
    puts [format "tree_fix_rams: AFTER %s: %.1f -> %.1f ps" $full $old_arr $new_arr]
  }
}

proc tree_after {} { tree_near; tree_split 140 80 BUFx16f_ASAP7_75t_R; tree_fix_rams; tree_ties; estimate_parasitics -placement; tree_io }
if {[llength [info commands repair_timing_helper]] && ![llength [info commands edgea_orig_repair_timing_helper]]} {
  rename repair_timing_helper edgea_orig_repair_timing_helper
  proc repair_timing_helper {args} { edgea_orig_repair_timing_helper -max_buffer_percent 80 {*}$args }
}
