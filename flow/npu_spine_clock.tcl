# Clock of npu_spine, read by clock_plan.tcl: one line of repeaters up, one down. Every output cell hangs on it at its height, behind as many delay
# cells as it takes for the registers behind the pin to tick with the latest ones of the strip. A place in a region without metal 6 gets its tap at
# the next height where a via from metal 7 comes through (sp_y).
source /proj/flow/npu_spine_places.tcl
source /proj/flow/npu_clock_pairs.tcl
proc cp_delay {name master k} {                          ;# instead of the one of clock_plan.tcl: the chain in rows of five between the edges of the spine
  set tap [$::cp_block findInst cp_t_$name]; set n [[$tap findITerm Y] getNet]; set y [expr {[[$tap getBBox] yMin] / 1000.0}]
  set sinks {}; foreach it [$n getITerms] { if {[$it isInputSignal]} { lappend sinks $it } }
  foreach m [cp_masters $master $k] {
    set j [incr ::cp_n]; set at [expr {[incr ::sp_used($name)] - 1}]; set r [expr {$at / 5}]; set c [expr {$r % 2 ? 4 - $at % 5 : $at % 5}]
    set n [cp_buf $m $n [expr {0.7 + 0.7 * $c}] [expr {$y + 0.27 * ($r + 1)}] cp_d_${name}_$j]
    $n setSigType SIGNAL                                  ;# short wires on the lower metals
  }
  foreach it $sinks { $it disconnect; $it connect $n }
}
proc clock_tree_synthesis {args} { puts "spine: the clock is made by npu_spine_clock.tcl" }
set_wire_rc -clock -layer M7
set sp_top [ord::dbu_to_microns [[[ord::get_db_block] getDieArea] yMax]]
cp_line up   clk [list 2.4 $::sp_root] [list 2.4 $sp_top]
cp_line down clk [list 2.4 [expr {$::sp_root - 0.54}]] [list 2.4 0]
foreach p [lsort [array names ::sp_ps ck_*]] {
  regsub -all {[\[\]]} $p _ name; set y [sp_y $p]
  set leaf [[[[$::cp_block findBTerm $p] getNet] getFirstOutput] getInst]
  set n [cp_buf $::cp_fine [cp_net_at [expr {$y >= $::sp_root - 5 ? "up" : "down"}] $y] 1.6 $y cp_t_$name]; $n setSigType SIGNAL
  set it [$leaf findITerm A]; $it disconnect; $it connect $n
  lappend ::cp_branches [list through $name - $p $::sp_ps($p)]
}
set n [cp_buf $::cp_fine [cp_net_at up $::sp_root] 1.6 [expr {$::sp_root + 0.54}] cp_t_reset]; $n setSigType SIGNAL
set n [cp_buf $::cp_fine $n 1.6 [expr {$::sp_root + 0.81}] cp_r_reset]
foreach f $::cp_flat { set it [lindex $f 0]; if {[$it getNet] ne "NULL" && [[$it getNet] getName] eq "clk"} { $it disconnect; $it connect $n } }
lappend ::cp_branches [list region reset [$n getName]]
set ::cp_flat {}
