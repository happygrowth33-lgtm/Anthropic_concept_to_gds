# Use the actual reopened four-buffer CTS placement and the verified R2 lane views.
set fh [open /tmp/code/lane_sta.tcl r]
set source_text [read $fh]
close $fh
set hook {read_db $home/4_cts.odb}
if {[string first $hook $source_text] < 0} {error "unknown STA preamble"}
eval [string map [list $hook {read_db /tmp/selected/lane_clock.odb}] $source_text]
if {$variant ne "r2" || [llength [$block getInsts]] != 38290} {error "unexpected candidate"}
set targets [get_pins *u_lane/r_*]
puts "TARGETS [llength $targets]"
set pins {}
foreach p $targets {
  set plain [string map {\\ {}} [get_full_name $p]]
  if {[regexp {lane\[[0-3]\]\.u_lane/r_(data\[[0-9]+\]|valid)$} $plain]} {lappend pins $p}
}
if {[llength $pins] != 2052} {error "unexpected data/valid pin count [llength $pins]"}
foreach mode {max min} {
  set n 0
  foreach path [find_timing_paths -to $pins -path_delay $mode -group_path_count 8192 -endpoint_path_count 1 -sort_by_slack] {
    set from [string map {\\ {}} [get_full_name [get_property $path startpoint]]]
    set to [string map {\\ {}} [get_full_name [get_property $path endpoint]]]
    puts "LANE_POINT $mode [format %.5f [get_property $path slack]] $from $to"
    incr n
  }
  puts "LANE_COUNT $mode $n"
  if {$n != 2052} {error "missing constraint on a lane input"}
}
puts "WINDOW_COMPLETE"
