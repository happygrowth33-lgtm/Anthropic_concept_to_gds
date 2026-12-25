# Clock tree alone, on the finished placement of a run: ARGS = arguments of clock_tree_synthesis, CLKPIN = "x y" (um) moves the clock pin
# to the right edge there. Prints the skew, the arrival at memories and registers, the worst paths before any repair.
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input 3_place.odb
if {[info exists ::env(CLKPIN)] && $::env(CLKPIN) ne ""} {
  lassign $::env(CLKPIN) x y
  set t [[ord::get_db_block] findBTerm clk]; foreach p [$t getBPins] { odb::dbBPin_destroy $p }
  set p [odb::dbBPin_create $t]; set l [[ord::get_db_tech] findLayer M4]
  odb::dbBox_create $p $l {*}[lmap v [list [expr {$x-0.084}] [expr {$y-0.012}] $x [expr {$y+0.012}]] {ord::microns_to_dbu [format %.3f $v]}]
  $p setPlacementStatus FIRM
}
repair_clock_inverters
set_dont_use $::env(DONT_USE_CELLS)
set t0 [clock seconds]
clock_tree_synthesis {*}$::env(ARGS)
if {[info exists ::env(SPLIT)] && $::env(SPLIT) ne ""} { source /work/hbf_wr_cores_pre_cts.tcl; tree_after }
if {[info exists ::env(NODP)] && $::env(NODP) ne ""} {} elseif {[catch {detailed_placement -quiet} r]} { puts "RESULT placement: $r" }
estimate_parasitics -placement
puts "RESULT args $::env(ARGS) seconds [expr {[clock seconds] - $t0}]"
report_clock_skew
array set lat {}
foreach i [get_cells -hierarchical *] {
  set ref [get_property $i ref_name]
  if {[string match ram2p_* $ref] || [string match hbf_* $ref]} { set k mem; set pin clk } elseif {[string match DFF* $ref] || [string match DLL* $ref] || [string match ICG* $ref]} { set k [string range $ref 0 2]; set pin CLK } else continue
  set p [get_pins [get_full_name $i]/$pin]
  set a [get_property $p arrival_max_rise]
  lappend lat($k) $a
  if {$k eq "mem"} { puts "RESULT  macro [get_full_name $i] at $a slew [get_property $p slew_max] cap [get_property [get_lib_pins */$ref/clk] capacitance]" }
}
foreach k [array names lat] { set v [lsort -real $lat($k)]; set n [llength $v]; puts "RESULT $k n $n min [lindex $v 0] 10% [lindex $v [expr {$n/10}]] median [lindex $v [expr {$n/2}]] 90% [lindex $v [expr {9*$n/10}]] max [lindex $v end]" }
# the way of the clock to the two latest and the two earliest registers: arrival, slew, driver, number of sinks, size of the net in um
proc chain {pin} {
  set txt ""
  for {set k 0} {$k < 12} {incr k} {
    set it [[ord::get_db_block] findITerm $pin]; set net [$it getNet]; set d [$net getFirstOutput]; set bb [$net getTermBBox]
    set size "[expr {([$bb xMax]-[$bb xMin])/1000}]x[expr {([$bb yMax]-[$bb yMin])/1000}]"
    append txt " | [format %.0f [get_property [get_pins $pin] arrival_max_rise]] ps slew [format %.0f [get_property [get_pins $pin] slew_max]] n [expr {[llength [$net getITerms]]-1}] $size"
    if {$d eq "NULL"} break
    set i [$d getInst]; append txt " <- [regsub {_ASAP7_75t_R} [[$i getMaster] getName] {}] [$i getName]"
    set in ""; foreach x [$i getITerms] { if {[$x isInputSignal] && [[$x getMTerm] getName] in {A CLK}} { set in [$i getName]/[[$x getMTerm] getName] } }
    if {$in eq ""} break; set pin $in
  }
  return $txt
}
set all {}
foreach i [[ord::get_db_block] getInsts] { if {[string match DFF* [[$i getMaster] getName]]} { set n [$i getName]/CLK; lappend all [list [get_property [get_pins $n] arrival_max_rise] $n] } }
set all [lsort -real -index 0 $all]
foreach x [list [lindex $all 0] [lindex $all 1] [lindex $all end-40] [lindex $all end-1] [lindex $all end]] { if {[catch {chain [lindex $x 1]} r]} { puts "RESULT way error $r" } else { puts "RESULT way [lindex $x 1]$r" } }
set slow 0; set worst 0; set nb 0
foreach net [[ord::get_db_block] getNets] {
  if {[$net getSigType] ne "CLOCK"} continue
  set d [$net getFirstOutput]; if {$d eq "NULL"} continue
  incr nb
  foreach x [$net getITerms] { if {$x eq $d} continue; set s [get_property [get_pins [[$x getInst] getName]/[[$x getMTerm] getName]] slew_max]; if {$s > 160} {incr slow}; if {$s > $worst} {set worst $s} }
}
puts "RESULT clock nets with a driver $nb, clock pins with a slew above 160 ps $slow, worst $worst"
puts "RESULT worst setup [sta::format_time [sta::worst_slack_cmd max] 1] hold [sta::format_time [sta::worst_slack_cmd min] 1]"
report_checks -path_delay max -from [all_registers -clock_pins] -format full_clock_expanded -digits 1
exit
