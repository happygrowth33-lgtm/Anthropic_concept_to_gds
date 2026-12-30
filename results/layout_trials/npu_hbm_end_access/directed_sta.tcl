# Evaluate the filled pair DB and its routed SPEF with the project signoff code.
set fh [open /proj/flow/signoff.tcl r]
set original [read $fh]
close $fh
set cut [string first {say registers} $original]
set start [string first {# The rule for every block:} $original]
set last [string first {# Edges at our output pins} $original $start]
if {$cut<1 || $start<=$cut || $last<=$start} {error "project timing flow changed"}
eval [string range $original 0 [expr {$cut-1}]]
if {$corner ni {TT FF SS} || $block ne "npu_hbm_end" || $check_ps!=1000 || ![design_is_routed]} {error "wrong timing inputs"}
set count 0
foreach inst [[ord::get_db_block] getInsts] {
    if {[[$inst getMaster] isBlock]} {incr count}
}
if {$count!=24 || [llength [[ord::get_db_block] getBTerms]]!=10058} {error "unexpected terminal or memory count"}
puts "FINAL_PAIR $count"
report_check_types -max_slew -violators -digits 3
report_checks -from [get_clocks clk] -to [get_clocks clk] -path_delay max -format full_clock_expanded -fields {slew cap fanout} -digits 3
foreach mode {min max} {
    set n 0
    foreach p [find_timing_paths -from [get_clocks clk] -to [get_clocks clk] -slack_max 0 -path_delay $mode -group_path_count 32768 -endpoint_path_count 1 -sort_by_slack] {
        puts "NEG $mode [format %.5f [get_property $p slack]] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]"
        incr n
    }
    if {$n>=32768} {error "truncated endpoints"}
    puts "NEG_TOTAL $mode $n"
    report_checks -path_delay $mode -format full_clock_expanded -fields {slew cap fanout} -digits 3
}
eval [string range $original $start [expr {$last-1}]]
puts "PAIR_CORNER_DONE $corner"
