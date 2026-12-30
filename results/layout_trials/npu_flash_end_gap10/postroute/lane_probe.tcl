# Read-only test on the accepted R2 lane. Preserve extracted SPEF and original sign-off.
set fh [open /proj/flow/signoff.tcl r]
set orig [read $fh]
close $fh
set cut [string first {with_output_to_variable t { report_clock_min_period -clocks clk }} $orig]
if {$cut<1} {error "signoff preamble has changed"}
eval [string range $orig 0 [expr {$cut-1}]]
if {$block ne "npu_rd_lane" || $corner ne "TT" || $check_ps!=1000} {error "wrong design"}
set pin [get_ports {wr_o[128]}]
if {[llength $pin]!=1} {error "missing target"}
report_checks -from [get_clocks clk] -to $pin -path_delay max -format full_clock_expanded -fields {slew cap fanout} -digits 3
foreach ff {5.76 20.7 23.04} {
  set_load $ff $pin
  foreach mode {max min} {
    set paths [find_timing_paths -from [get_clocks clk] -to $pin -path_delay $mode -group_path_count 4 -endpoint_path_count 1 -sort_by_slack]
    if {[llength $paths]!=1} {error "unexpected target count at $ff $mode"}
    set sp [get_full_name [get_property [lindex $paths 0] startpoint]]
    puts "TARGET $ff $mode $sp"
    report_checks -from [get_clocks clk] -to $pin -path_delay $mode -format full_clock_expanded -fields {slew cap fanout} -digits 3
  }
}
puts "LANE_PROBE_DONE"
