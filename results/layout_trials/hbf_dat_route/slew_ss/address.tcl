# Measure downstream paths of each branch before considering any hold-buffer change.
if {$block ne "hbf_dat" || $check_ps != 1000} {error "wrong address trial"}
set previous {}
foreach cell {hold40244 hold40248 hold37774 place21202 place21201 place21200} {
    set pin [get_pins $cell/Y]
    if {[llength $pin] != 1} {error "missing pin $cell/Y"}
    set which {}
    foreach mode {min max} {
        set seen {}
        set target 0
        set items [find_timing_paths -through $pin -path_delay $mode -group_path_count 512 -endpoint_path_count 1 -sort_by_slack]
        foreach item $items {
            set launch [string map {\\ {}} [get_full_name [get_property $item startpoint]]]
            set capture [string map {\\ {}} [get_full_name [get_property $item endpoint]]]
            if {[dict exists $seen $capture]} {error "duplicate endpoint $capture"}
            dict set seen $capture 1
            if {$capture eq {u_wr.bank[1].u_data.m.col[3].u_ram/raddr[1]}} {set target 1}
            puts "ADDRESS_PATH $corner $cell $mode [format %.5f [get_property $item slack]] $launch $capture"
        }
        if {!$target || [dict size $seen]>=512} {error "incomplete address scan on $cell"}
        puts "ADDRESS_COUNT $corner $cell $mode [dict size $seen]"
        lappend which [lsort [dict keys $seen]]
    }
    if {[lindex $which 0] ne [lindex $which 1]} {error "setup and hold sinks differ"}
    if {[llength $previous]} {
        foreach sink [lindex $which 0] {
            if {$sink ni $previous} {error "downstream sink outside parent branch $sink"}
        }
    }
    set previous [lindex $which 0]
}
puts "ADDRESS_COMPLETE $corner $latency"
