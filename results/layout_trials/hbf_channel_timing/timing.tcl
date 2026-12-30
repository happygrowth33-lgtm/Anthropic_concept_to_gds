# TT STA on a fresh read of the unchanged parent. All time values are ps.
source /OpenROAD-flow-scripts/flow/platforms/asap7/liberty_suppressions.tcl
set libs [lsort [glob /tmp/libs/*.blib]]
if {[llength $libs]!=14} {error "expected five cell libraries and nine macro libraries"}
foreach f $libs {read_liberty $f}
set stem $::env(STEM)
read_db /tmp/in/$stem.odb
read_sdc /tmp/in/$stem.sdc
source /tmp/flow/long_wires_rc.tcl
puts "STAGE $stem"
if {[file exists /tmp/out/changes.tsv]} {
    source /tmp/diag/apply.tcl
}
estimate_parasitics -placement
puts "SECTION floating"
if {[catch {report_floating_nets -verbose} msg]} {puts "FLOAT_ERROR $msg"}
foreach d {max min} {
    puts "SECTION all_$d"
    report_worst_slack -$d -digits 4
    report_tns -$d -digits 4
    report_checks -path_delay $d -digits 4 -group_path_count 6 -sort_by_slack -fields {capacitance slew fanout net}
}
foreach {key pattern} {reset u_channel.u_rst_mgt/*/RESETN parity u_sbreg.u_mux.t_par*/D} {
    set pins [get_pins -quiet $pattern]
    puts "SECTION $key [llength $pins]"
    if {[llength $pins]} {report_checks -to $pins -path_delay max -digits 4 -group_path_count 2 -sort_by_slack}
}
set a [get_pins -quiet u_channel.u_boot/own]
set b [get_pins -quiet u_channel.u_blk/tb_ready]
puts "SECTION boot [llength $a] [llength $b]"
if {[llength $a] && [llength $b]} {report_checks -through $a -through $b -path_delay max -digits 4}
puts "TIMING_DONE $stem"
