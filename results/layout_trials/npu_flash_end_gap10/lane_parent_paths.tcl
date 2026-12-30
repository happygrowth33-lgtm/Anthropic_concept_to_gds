# Record the whole parent in addition to the four lane input interfaces.
source /tmp/code/lane_interfaces.tcl
set count 0
set sum 0.0
foreach path [find_timing_paths -path_delay max -group_path_count 4096 -endpoint_path_count 1 -sort_by_slack -slack_max 0.0] {
  set start [string map {\\ {}} [get_full_name [get_property $path startpoint]]]
  set end [string map {\\ {}} [get_full_name [get_property $path endpoint]]]
  set delay [get_property $path slack]
  puts "PARENT_NEG [format %.5f $delay] $start $end"
  set sum [expr {$sum + $delay}]
  incr count
}
puts "PARENT_NEG_END $count $sum"
report_checks -path_delay max -group_path_count 32 -endpoint_path_count 1 -sort_by_slack -slack_max 0.0 -digits 5
report_check_types -max_slew -max_capacitance -max_fanout -violators -digits 4
puts "PARENT_ANALYSIS_COMPLETE"
