set gate [get_pins _098543_/Y]
if {[llength $gate]!=1} {error "missing enable gate"}
foreach mode {max min} {
    set seen {}
    foreach item [find_timing_paths -through $gate -path_delay $mode -group_path_count 512 -endpoint_path_count 1 -sort_by_slack] {
        set launch [string map {\\ {}} [get_full_name [get_property $item startpoint]]]
        set capture [string map {\\ {}} [get_full_name [get_property $item endpoint]]]
        if {[dict exists $seen $capture]} {error "duplicate endpoint $capture"}
        dict set seen $capture 1
        puts "ENABLE_PATH $corner $mode [format %.5f [get_property $item slack]] $launch $capture"
    }
    puts "ENABLE_COUNT $corner $mode [dict size $seen]"
    if {[dict size $seen]<8 || [dict size $seen]>=512} {error "incomplete enable coverage"}
}
puts "ENABLE_COMPLETE $corner"
