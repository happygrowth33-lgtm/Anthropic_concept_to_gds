# Query paths through the original sink pins of the only two altered nets.
# Use the shared 1,000 ps rule and the original global routing model.
if {$block ne "hbf_dat" || $check_ps != 1000} {error "wrong HBF design"}
set top [ord::get_db_block]
foreach {target label} {wire27538 net20906 wire28007 net23877} {
    set sink [$top findInst $target]
    set term [$sink findITerm A]
    if {[[$term getNet] getName] ne $label} {error "wrong connectivity at $target"}
    set pins [get_pins $target/A]
    if {[llength $pins]!=1} {error "ambiguous pin $target"}
    foreach mode {max min} {
        set items [find_timing_paths -through $pins -path_delay $mode -group_path_count 4096 -endpoint_path_count 1 -sort_by_slack]
        set count 0
        foreach item $items {
            set src [string map {\\ {}} [get_full_name [get_property $item startpoint]]]
            set dst [string map {\\ {}} [get_full_name [get_property $item endpoint]]]
            puts "CROSS_PATH $corner $label $mode [format %.6f [get_property $item slack]] $src $dst"
            incr count
        }
        puts "CROSS_COUNT $corner $label $mode $count"
        if {!$count || $count>=4096} {error "insufficient path coverage for $label"}
    }
    report_checks -through $pins -path_delay max -format full_clock_expanded -fields {slew cap fanout} -digits 5
}
puts "CROSS_COMPLETE $corner"
