# Compare two extracted lane layouts with one saved TT constraint file.
# Mount the layout at /work, its sources at /proj and the reference at /tmp/baseline.
set f [open /proj/flow/signoff.tcl]
set header [read $f]
close $f
set pos [string first {read_db $base.odb} $header]
if {$pos < 0 || $::env(CORNER) ne "TT"} { error "expected standard TT signoff" }
eval [string range $header 0 [expr {$pos-1}]]
read_db $base.odb
read_sdc /tmp/baseline/results/asap7/npu_rd_lane/base/6_final.sdc
if {![file exists $base.spef]} {error "missing extracted SPEF"}
read_spef $base.spef
foreach {type from to} {reg clk clk in io clk out clk io thru io io} {
  foreach delay {max min} {
    set paths [find_timing_paths -path_delay $delay -group_path_count 10000 -unique_paths_to_endpoint -from [get_clocks $from] -to [get_clocks $to] -slack_max 50]
    set count 0
    foreach p $paths {
      set slack [get_property $p slack]
      if {$slack < 0} {incr count}
      puts "NEAR $type $delay [format %.3f $slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]"
    }
    set worst 1e9
    foreach p [find_timing_paths -path_delay $delay -from [get_clocks $from] -to [get_clocks $to]] {
      set worst [expr {min($worst,[get_property $p slack])}]
    }
    if {$worst < 1e9} {puts "FIXED_TT $type $delay [format %.3f $worst] $count"}
  }
}
report_check_types -max_slew -violators -digits 3
report_check_types -max_capacitance -violators -digits 3
report_checks -path_delay max -from [get_clocks clk] -to [get_clocks clk] -group_path_count 6 -unique_paths_to_endpoint -fields {slew capacitance fanout} -digits 3
puts "FIXED_TT_COMPLETE"
