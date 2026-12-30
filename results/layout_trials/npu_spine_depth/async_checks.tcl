# Reapply the run's own timing block, including its strict derates.
set f [open /proj/flow/signoff.tcl]
set script [read $f]
close $f
set stop [string first "# Power, see busy.tcl." $script]
if {$stop < 0} {error "signoff script format changed"}
eval [string range $script 0 [expr {$stop - 1}]]
puts "ASYNC_BEGIN $::env(CORNER)"
foreach type {recovery removal min_pulse_width min_period} {
  puts "CHECK $type"
  report_check_types -$type -max_count 8 -format end -digits 2 -no_line_splits
}
foreach delay {max min} {
  report_checks -from [get_ports rst_n] -to [get_clocks clk] -path_delay $delay -group_path_count 2 -endpoint_path_count 1 -format full_clock_expanded -digits 2
}
puts "ASYNC_DONE $::env(CORNER)"
