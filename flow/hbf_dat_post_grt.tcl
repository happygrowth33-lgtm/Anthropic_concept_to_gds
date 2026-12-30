# POST_GLOBAL_ROUTE_TCL of hbf_dat. The repair of the slews puts repeaters where the wires need them, the legaliser moves some of them 100 um away, and the flow has
# only one round of both. Measured on v3: a wire with a slew of 769 ps is left. So: once or twice more, only what is needed, then the guides again.
proc over_slew {} {
  with_output_to_variable t { report_check_types -max_slew -violators -digits 1 }
  return [regexp -all -line {\(VIOLATED\)} $t]
}
proc again_say {what} { puts [format "again, $what: %d slews over the limit, set-up %.1f, hold %.1f" [over_slew] [worst_slack -max] [worst_slack -min]] }
proc again_place {} {
  log_cmd global_route -start_incremental {*}$::allow_congestion
  detailed_placement_helper -quiet
  # Give the marker writer a path for every incremental pass, as in ORFS global_route.tcl.
  log_cmd global_route -end_incremental {*}$::allow_congestion \
    -congestion_report_file $::env(REPORTS_DIR)/congestion_hbf_dat_[incr ::hbf_dat_pass].rpt
  log_cmd estimate_parasitics
}
set ::hbf_dat_pass 0
again_say start
for {set round 1} {$round <= 2} {incr round} {
  set bad 0
  if {[over_slew] > 0} { set bad 1; repair_design_helper; again_place; again_say "slews $round" }
  if {[worst_slack -max] < 0.6 * $::env(SETUP_SLACK_MARGIN) || [worst_slack -min] < 0.8 * $::env(HOLD_SLACK_MARGIN)} { set bad 1; repair_timing_helper; again_place; again_say "slacks $round" }
  if {!$bad} break
}
check_placement -verbose
write_guides $::env(RESULTS_DIR)/route.guide
