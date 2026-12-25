# Does the clock plan of the core work, and how equal is it? On a finished placement, without legal places for the new cells.
set ::env(NOLAT) 1; source /read/paths_head.tcl
proc detailed_placement_helper {args} {}
set ::env(CLOCK_PORT) clk; set ::env(CLOCK_PLAN) /proj/flow/hbf_rd_core_clock.tcl; set ::env(CLOCK_DEPTHS) /proj/flow/hbf_rd_core_depths.txt
set t0 [clock seconds]
set ::env(GATE_SINKS) 25; source /proj/flow/gate_groups.tcl
source /proj/flow/clock_plan.tcl
puts "PLAN built after [expr {[clock seconds] - $t0}] s, [llength $::cp_branches] branches"
clock_tree_synthesis {*}$::env(CTS_ARGS)
puts "PLAN tree after [expr {[clock seconds] - $t0}] s"
if {[info exists ::env(TIES)]} { source /proj/flow/hbf_wr_cores_pre_cts.tcl; tree_ties; estimate_parasitics -placement; repair_design -verbose -slew_margin 25 -cap_margin 10; estimate_parasitics -placement; puts "PLAN ties and enables after [expr {[clock seconds] - $t0}] s" }
if {[info exists ::env(WAY)]} {        ;# the way of the clock to a macro, before the balance
  set_propagated_clock [all_clocks]; estimate_parasitics -placement
  foreach w $::env(WAY) { foreach i [$::cp_block getInsts] { if {[$i isBlock] && [string match $w [string map {\\ {}} [$i getName]]]} {
    set to [get_pins -of_objects [get_cells [$i getName]] -filter "direction==input"]
    report_checks -to $to -path_delay max -format full_clock_expanded -fields {slew cap input net fanout} -digits 1; break } } }
}
proc ends {net} {                      ;# registers behind a region: arrival, name, place, the driver of their net, its cell and place
  set o {}; set todo [list [$::cp_block findNet $net]]
  while {[llength $todo]} {
    set todo [lassign $todo n]; set d [[$n getFirstOutput] getInst]
    foreach it [$n getITerms] {
      if {![$it isInputSignal]} { continue }
      set i [$it getInst]; set v [cp_at $it]; set on [[$i getFirstOutput] getNet]
      if {$v >= 0} { lappend o [list $v [string map {\\ {}} [$i getName]] [lmap c [$i getLocation] {expr {round($c / 1000.0)}}] [string map {\\ {}} [$d getName]] [[$d getMaster] getName] [lmap c [$d getLocation] {expr {round($c / 1000.0)}}]] } elseif {$on ne "NULL"} { lappend todo $on }
    }
  }
  return [lsort -real -index 0 $o]
}
if {[info exists ::env(WAY_ONLY)]} { cp_arrivals
  foreach b $::cp_branches {
    if {[lindex $b 0] ne "region"} { continue }; set e [ends [lindex $b 2]]
    if {[lindex $e end 0] - [lindex $e 0 0] > 60} { puts "ENDS [lindex $b 1]"; foreach x [concat [lrange $e 0 1] [lrange $e end-3 end]] { puts "ENDS   $x" } }
  }
  foreach b $::cp_branches { lassign [cp_time $b] m lo hi; puts [format "PLAN %-8s %-10s %6.0f (%.0f..%.0f)" [lindex $b 0] [lindex $b 1] $m $lo $hi] }; exit }
rename cp_iterm cp_iterm_any
proc cp_iterm {what} { if {![info exists ::cp_found($what)]} { set ::cp_found($what) [cp_iterm_any $what] }; return $::cp_found($what) }
set t [cp_balance 6]
puts "PLAN balanced after [expr {[clock seconds] - $t0}] s: $t"
set f [open /proj/flow/hbf_rd_core_post_cts.tcl]; set x [read $f]; close $f; regexp {proc cp_look.*?\n\}\n} $x x; eval $x; cp_look $t
estimate_parasitics -placement; cp_arrivals
foreach b $::cp_branches { lassign [cp_time $b] m lo hi; puts [format "PLAN %-8s %-10s %6.0f (%.0f..%.0f)" [lindex $b 0] [lindex $b 1] $m $lo $hi] }
if {[info exists ::env(OUT)]} { write_db /out/$::env(OUT).odb; write_sdc /out/$::env(OUT).sdc; set f [open /out/$::env(OUT).txt w]; foreach b $::cp_branches { puts $f $b }; close $f }
set worst 0; set big 0
foreach n [$::cp_block getNets] { if {[$n getSigType] ne "CLOCK"} { continue }
  foreach it [$n getITerms] { if {[$it isInputSignal]} { set s [get_property [get_pins [string map {\\ {}} "[[$it getInst] getName]/[[$it getMTerm] getName]"]] slew_max]; if {$s > 160} { incr big }; if {$s > $worst} { set worst $s; set where "[[$it getInst] getName] [[[$it getInst] getMaster] getName] [[$it getInst] getLocation]" } } } }
puts "PLAN clock pins with a slew over 160 ps: $big, worst $worst at $where"
exit
