# Collect native minimum delay paths and common setup paths without changing constraints.
proc audit_paths {kind} {
    set number 0
    set bad 0
    foreach p [find_timing_paths -path_delay $kind -group_path_count 512 -endpoint_path_count 1 -sort_by_slack] {
        set slack [get_property $p slack]
        if {$slack>60} {continue}
        set a [string map {\\ {}} [get_full_name [get_property $p startpoint]]]
        set b [string map {\\ {}} [get_full_name [get_property $p endpoint]]]
        puts "EDGE_SLACK $kind [format %.5f $slack] $a $b"
        incr number
        if {$slack<0} {incr bad}
    }
    puts "EDGE_PATHS $kind $number $bad"
    if {$bad>0 && $bad<100} {
        puts "EDGE_CHECKS $kind"
        report_checks -path_delay $kind -slack_max 0 -group_path_count 100 -endpoint_path_count 1 -sort_by_slack -digits 4 -fields {slew cap fanout}
        puts "EDGE_END $kind"
    }
}
audit_paths min
