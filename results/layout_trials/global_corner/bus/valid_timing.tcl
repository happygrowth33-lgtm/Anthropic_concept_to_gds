# Collect both early and late endpoints for each write-enable tree.
if {$block ne "npu_edge_a"} {error "unexpected block"}
set ports [get_ports {f_v*}]
if {[llength $ports]!=4} {error "expected four write-enable inputs"}
foreach port $ports {
    set label [string map {\\ {}} [get_full_name $port]]
    foreach delay {max min} {
        set sinks {}
        set memories 0
        foreach path [find_timing_paths -from $port -to [get_clocks clk] -path_delay $delay -group_path_count 8192 -endpoint_path_count 1 -sort_by_slack] {
            set a [string map {\\ {}} [get_full_name [get_property $path startpoint]]]
            set b [string map {\\ {}} [get_full_name [get_property $path endpoint]]]
            if {$a ne $label || [dict exists $sinks $b]} {error "unexpected path $a $b"}
            if {[string match "*.u_ram/we" $b]} {incr memories}
            dict set sinks $b 1
            puts "ENABLE_PATH $delay [format %.5f [get_property $path slack]] $a $b"
        }
        puts "ENABLE_COUNT $label $delay [dict size $sinks] $memories"
        if {$memories!=4} {error "incomplete write-enable timing"}
    }
}
