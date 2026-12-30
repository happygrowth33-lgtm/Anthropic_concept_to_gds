# Repeat the identical block setup. Include the closest internal paths with higher precision.
source /tmp/time.tcl
foreach mode {max min} {
    set i 0
    foreach p [find_timing_paths -from [get_clocks clk] -to [get_clocks clk] -path_delay $mode -group_path_count 10 -endpoint_path_count 1 -sort_by_slack] {
        set src [string map {\\ {}} [get_full_name [get_property $p startpoint]]]
        set dst [string map {\\ {}} [get_full_name [get_property $p endpoint]]]
        puts "NEAREST $mode [incr i] [format %.6f [get_property $p slack]] $src $dst"
    }
    if {$i!=10} {error "incomplete path sample"}
    report_checks -from [get_clocks clk] -to [get_clocks clk] -path_delay $mode -format full_clock_expanded -fields {slew cap fanout} -digits 5
}
puts "C3_TIMING $corner"
