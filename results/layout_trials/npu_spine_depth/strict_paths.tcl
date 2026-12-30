# Use the run's own assumptions through the strict timing block. Supply /work/results
# without a /work/views directory so that no existing timing library is rewritten.
set f [open /proj/flow/signoff.tcl]
set script [read $f]
close $f
set stop [string first "# Power, see busy.tcl." $script]
if {$stop < 0} {error "signoff script format changed"}
eval [string range $script 0 [expr {$stop - 1}]]
foreach {kind src dst} {strict_in io clk strict_out clk io strict_internal clk clk} {
  puts "HOLD_PATH $kind [slack min $src $dst]"
  report_checks -path_delay min -from [get_clocks $src] -to [get_clocks $dst] -format full_clock_expanded -digits 2
}
puts "DONE_STRICT $::env(CORNER)"
