# The clock tree step of the core as the flow does it, on a placed database: hooks before and behind it. GIVEN=/out/<dir>/delays.txt first round with these delays. PLACE=1 with legal places, else without (short, for the scripts).
set ::env(NOLAT) 1; source /read/paths_head.tcl
foreach {k v} {OBJECTS_DIR /out/obj CLOCK_PORT clk CLOCK_PLAN /proj/flow/hbf_rd_core_clock.tcl CLOCK_DEPTHS /proj/flow/hbf_rd_core_depths.txt LAYER_PARASITICS_FILE /proj/flow/long_wires_rc.tcl
  GATE_SINKS 25 CS_PINS 850 SETUP_SLACK_MARGIN 60 HOLD_SLACK_MARGIN 50 TNS_END_PERCENT 100 PLATFORM_DIR /OpenROAD-flow-scripts/flow/platforms/asap7} { set ::env($k) $v }
file mkdir /out/obj; set t0 [clock seconds]; proc mark {s} { puts "TRY [expr {[clock seconds] - $::t0}] s: $s"; flush stdout }
proc log_cmd {cmd args} { uplevel 1 [list $cmd {*}$args] }
proc detailed_placement_helper {args} { if {[info exists ::env(PLACE)]} { detailed_placement -max_displacement {1100 300} {*}$args } }
proc repair_timing_helper {args} { if {[info exists ::env(PLACE)]} { repair_timing -setup_margin 60 -hold_margin 50 -repair_tns 100 -verbose } }
proc report_metrics {args} {}
if {[info exists ::env(STAY)]} {       ;# without the placer's pass at the start (2 minutes)
  set f [open /proj/flow/hbf_rd_core_pre_cts.tcl]; set x [read $f]; close $f; regsub {set ::env\(ROOM_AGAIN\)[^\n]*} $x {} x; set f [open /tmp/pre.tcl w]; puts $f $x; close $f; source /tmp/pre.tcl
} else { source /proj/flow/hbf_rd_core_pre_cts.tcl }
mark "plan built, [llength $::cp_branches] branches"
if {[info exists ::env(GIVEN)]} {      ;# the first round with the delays of an earlier run (10 minutes less), the second one measures what they really bring
  rename cs_run cs_run_now; set ::given 0
  proc cs_run {corners} { if {![incr ::given]} {}; if {$::given == 1} { mark "given delays"; return [cs_given $::env(GIVEN)] }; set r [cs_run_now $corners]; mark "measured again"; return $r }
}
if {![info exists ::env(PLACE)]} { proc detailed_placement_helper {args} {} }
clock_tree_synthesis {*}$::env(CTS_ARGS); set_propagated_clock [all_clocks]; mark "tree"
tree_after; detailed_placement_helper; mark "ties, enables, places"
source /proj/flow/hbf_rd_core_post_cts.tcl; mark "scheduled"
if {[info exists ::env(OUT)]} { write_db /out/$::env(OUT).odb; write_sdc -no_timestamp /out/$::env(OUT).sdc }
exit
