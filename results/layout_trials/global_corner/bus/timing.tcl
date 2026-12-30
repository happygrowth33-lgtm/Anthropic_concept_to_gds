# Called before changing the block input/output budgets.
if {$block ne "npu_edge_a"} {error "the bus is on edge A"}
set inputs [get_ports {f_d*}]
if {[llength $inputs]!=2048} {error "wrong number of input ports"}
proc measure_bus {selection delay} {
    set starts {}
    set ends {}
    foreach path [find_timing_paths -from $selection -to [get_clocks clk] -path_delay $delay -group_path_count 4096 -endpoint_path_count 1 -sort_by_slack] {
        set a [string map {\\ {}} [get_full_name [get_property $path startpoint]]]
        set b [string map {\\ {}} [get_full_name [get_property $path endpoint]]]
        if {[dict exists $ends $b] || [dict exists $starts $a]} {error "duplicate path $a $b"}
        dict set starts $a 1
        dict set ends $b 1
        puts "BUS_SLACK $delay [format %.5f [get_property $path slack]] $a $b"
    }
    puts "BUS_COUNT $delay [dict size $ends]"
    if {[dict size $ends]!=2048} {error "missing SRAM paths"}
}
measure_bus $inputs max
measure_bus $inputs min
