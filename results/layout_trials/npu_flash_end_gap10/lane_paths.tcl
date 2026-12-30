source /tmp/code/lane_sta.tcl
puts "END_SETUP_PATHS"
report_checks -path_delay max -group_path_count 80 -slack_max 0 -digits 4 -sort_by_slack
puts "END_HOLD_PATHS"
report_checks -path_delay min -group_path_count 40 -slack_max 50 -digits 4 -sort_by_slack
puts "END_ELECTRICAL"
report_check_types -max_slew -max_capacitance -max_fanout -violators -digits 4
puts "END_ANALYSIS_COMPLETE $variant"
