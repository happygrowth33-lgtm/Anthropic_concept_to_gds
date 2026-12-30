# Repeat the project setup with exactly the same extracted parasitics and clocks.
set fh [open /proj/flow/signoff.tcl r]
set original [read $fh]
close $fh
set cut [string first {with_output_to_variable t { report_clock_min_period -clocks clk }} $original]
if {$cut<1 || [string first {say hold_reg_wns_ps} $original]>=$cut} {error "signoff.tcl has changed"}
eval [string range $original 0 [expr {$cut-1}]]
set lanes [get_cells *u_lane]
set link [get_cells u_link]
if {[llength $lanes]!=4 || [llength $link]!=1 || $block ne "npu_flash_end" || $check_ps!=1000} {error "unexpected block"}
proc query_buses {src dst tag mode} {
  set count 0
  foreach path [find_timing_paths -from $src -to $dst -path_delay $mode -group_path_count 16384 -endpoint_path_count 1 -sort_by_slack] {
    set from [string map {\\ {}} [get_full_name [get_property $path startpoint]]]
    set to [string map {\\ {}} [get_full_name [get_property $path endpoint]]]
    set slack_ps [get_property $path slack]
    puts "PAIR $tag $mode [format %.5f $slack_ps] $from $to"
    incr count
  }
  puts "PAIR_TOTAL $tag $mode $count"
  if {$count==0 || $count>=16384} {error "empty or truncated $tag $mode"}
}
foreach mode {max min} {
  query_buses $lanes $link outbound $mode
  query_buses $link $lanes inbound $mode
  set n 0
  foreach p [find_timing_paths -from [get_clocks clk] -to [get_clocks clk] -slack_max 0 -path_delay $mode -group_path_count 32768 -endpoint_path_count 1 -sort_by_slack] {
    set src [string map {\\ {}} [get_full_name [get_property $p startpoint]]]
    set dst [string map {\\ {}} [get_full_name [get_property $p endpoint]]]
    puts "NEG $mode [format %.5f [get_property $p slack]] $src $dst"
    incr n
  }
  if {$n>=32768} {error "truncated negative slack endpoints"}
  puts "NEG_TOTAL $mode $n"
}
puts "WINDOW_COMPLETE $corner"
