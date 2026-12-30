if {$block ne "hbf_dat" || $check_ps!=1000} {error "unexpected control timing setup"}
proc collect_group {label mode pins count} {
    global corner
    set options [list -path_delay $mode -group_path_count $count -endpoint_path_count 1 -sort_by_slack]
    if {[llength $pins]} {lappend options -through $pins}
    set items [find_timing_paths {*}$options]
    set seen {}
    set bad 0
    foreach item $items {
        set src [string map {\\ {}} [get_full_name [get_property $item startpoint]]]
        set dst [string map {\\ {}} [get_full_name [get_property $item endpoint]]]
        set val [get_property $item slack]
        if {$val<0} {incr bad}
        if {[dict exists $seen $dst] && [dict get $seen $dst]<=$val} {continue}
        dict set seen $dst $val
        puts "CONTROL_PATH $corner $label $mode [format %.4f $val] $src $dst"
    }
    puts "CONTROL_GROUP $corner $label $mode [llength $items] [dict size $seen] $bad $count"
    flush stdout
    if {[dict size $seen]==0} {error "empty path set"}
}
foreach cell {_060648_ place24999 place24998 _065708_ _065720_} {
    set pin [get_pins $cell/Y]
    if {[llength $pin]!=1} {error "missing control pin $cell"}
    collect_group $cell max $pin 1024
    collect_group $cell min $pin 1024
}
if {$corner eq "SS"} {collect_group block max {} 1536}
puts "CONTROL_COMPLETE $corner"
