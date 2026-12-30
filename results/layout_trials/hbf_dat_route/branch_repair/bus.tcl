# Query all 11 x 8 paths at their unchanged inverter pins after the common I/O rule.
if {$block ne "hbf_dat" || $check_ps != 1000} {error "wrong bus target"}
set bus {}
foreach cell {_092617_ _092616_ _092615_ _092614_ _092613_ _092612_ _092611_ _092610_ _092609_ _092608_ _097208_} {
    set pin [get_pins $cell/Y]
    if {[llength $pin]!=1} {error "missing $cell"}
    lappend bus [lindex $pin 0]
}
foreach mode {max min} {
    set seen {}
    foreach item [find_timing_paths -through $bus -path_delay $mode -group_path_count 512 -endpoint_path_count 1 -sort_by_slack] {
        set launch [string map {\\ {}} [get_full_name [get_property $item startpoint]]]
        set capture [string map {\\ {}} [get_full_name [get_property $item endpoint]]]
        if {[dict exists $seen $capture]} {error "duplicate endpoint $capture"}
        dict set seen $capture 1
        puts "BUS_PATH $corner $mode [format %.5f [get_property $item slack]] $launch $capture"
    }
    puts "BUS_COUNT $corner $mode [dict size $seen]"
    if {[dict size $seen]!=88} {error "unexpected bus coverage"}
}
puts "BUS_COMPLETE $corner"
