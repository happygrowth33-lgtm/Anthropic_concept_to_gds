# Include all constrained lane interfaces, including both read metadata buses.
source /tmp/code/lane_windows.tcl
set ends [get_cells *u_lane]
if {[llength $ends]!=4} {error "expected four lanes"}
foreach mode {max min} {
  set n 0
  foreach path [find_timing_paths -to $ends -path_delay $mode -group_path_count 16000 -endpoint_path_count 1 -sort_by_slack] {
    set from [string map {\\ {}} [get_full_name [get_property $path startpoint]]]
    set to [string map {\\ {}} [get_full_name [get_property $path endpoint]]]
    puts "FULL_POINT $mode [format %.5f [get_property $path slack]] $from $to"
    incr n
  }
  if {$n < 2052 || $n >= 16000} {error "incomplete lane list"}
  puts "FULL_COUNT $mode $n"
}
puts "INTERFACE_COMPLETE"
