# Explore non-inverting repeaters in both directions of the lane 0 and lane 3 link.
# The actual R2 macro contracts and the parent's four-buffer CTS trial stay fixed.
set f [open /tmp/code/lane_resize.tcl r]
set text [read $f]
close $f
set limit [string first {set origin BUFx24_} $text]
if {$limit<0} {error "missing CTS preamble"}
eval [string range $text 0 [expr {$limit-1}]]
set f [open /tmp/code/lane_buffers.tcl r]
set helper [read $f]
close $f
set lo [string first {set db_block $block} $helper]
set hi [string first {set initial [llength} $helper]
if {$lo<0 || $hi<=$lo} {error "missing placement helpers"}
eval [string range $helper $lo [expr {$hi-1}]]
set original [array get taken]
set targets {}
foreach p [concat [get_pins *u_lane/r_valid] [get_pins u_link/wr_a*]] {
 set full [string map {\\ {}} [get_full_name $p]]
 if {[regexp {^u_rd\.lane\[([03])\]\.u_lane/r_valid$} $full -> n]} {set k valid$n} elseif {[regexp {^u_link/wr_a\[([03])\]$} $full -> n]} {set k write$n} else {continue}
 set src($k) [expr {[string match valid* $k] ? [format {u_link/r_valid[%d]} $n] : [format {u_rd.lane[%d].u_lane/wr_o[128]} $n]}]
 set pin($k) $p
 set endpoint($full) $k
 lappend targets $p
 set inst [expr {[string match valid* $k] ? [lindex [lsort $lanes] $n] : "u_link"}]
 set dest($k) NULL
 foreach term [[$block findInst $inst] getITerms] {
  if {[string map {\\ {}} [[$term getMTerm] getName]] eq [lindex [split $full /] end]} {set dest($k) $term; break}
 }
 if {$dest($k) eq "NULL"} {error "missing load $full"}
 set fromnet($k) [$dest($k) getNet]
 set source($k) [$fromnet($k) getFirstOutput]
 set driver [string map {\\ {}} "[[$source($k) getInst] getName]/[[$source($k) getMTerm] getName]"]
 puts "BRIDGE $k $driver $full [xy $source($k)] [xy $dest($k)] [llength [$fromnet($k) getITerms]]"
 if {$driver ne $src($k) || [llength [$fromnet($k) getITerms]]!=2} {error "changed direct path $k"}
}
if {[llength $targets]!=4} {error "missing link targets"}
proc measure {tag} {
 global endpoint src targets
 estimate_parasitics -placement
 puts "MEASURE $tag"
 foreach mode {max min} {
  report_worst_slack -$mode -digits 5
  report_tns -$mode -digits 5
  set count 0
  foreach path [find_timing_paths -to $targets -group_path_count 8 -endpoint_path_count 1 -path_delay $mode -sort_by_slack] {
   set end [string map {\\ {}} [get_full_name [get_property $path endpoint]]]
   set start [string map {\\ {}} [get_full_name [get_property $path startpoint]]]
   set k $endpoint($end)
   if {$start ne $src($k)} {error "unexpected driver $start"}
   puts "WINDOW $tag $mode $k [format %.5f [get_property $path slack]]"
   incr count
  }
  if {$count!=4} {error "missing timing path"}
 }
 puts "END_MEASURE $tag"
}
measure reference
foreach k {valid0 valid3 write0 write3} {
 set buf($k) [sta::sta_to_db_inst [insert_buffer -buffer_cell BUFx12f_ASAP7_75t_R -load_pins [list $pin($k)] -buffer_name test_bridge_$k -net_name test_signal_$k]]
}
global_connect
if {[llength [$block getInsts]]!=38294} {error "wrong cell count"}
foreach strength {12f 6f 3} {
 foreach pct {18 50 82} {
  array unset taken
  array set taken $original
  foreach k {valid0 valid3 write0 write3} {
   set inst $buf($k)
   set master [[ord::get_db] findMaster BUFx[set strength]_ASAP7_75t_R]
   if {$master eq "NULL"} {error "missing driver $strength"}
   if {[$inst getMaster] ne $master} {$inst swapMaster $master}
   lassign [xy $source($k)] x1 y1
   lassign [xy $dest($k)] x2 y2
   set xx [expr {$x1+($x2-$x1)*$pct/100}]
   set yy [expr {$y1+($y2-$y1)*$pct/100}]
   set loc [place_near $inst $xx $yy $xx $yy]
   if {[[$inst findITerm A] getNet] ne $fromnet($k) || [[$inst findITerm Y] getNet] ne [$dest($k) getNet] || [$inst getMaster] ne $master} {error "incorrect net"}
   foreach rail {VDD VSS} {
    if {[[[$inst findITerm $rail] getNet] getName] ne $rail} {error "supply lost"}
   }
   puts "TEST_SITE $strength $pct $k $loc [$inst getOrient]"
  }
  check_placement -verbose
  measure [format {%s_%d} $strength $pct]
 }
}
puts "BRIDGE_COMPLETE"
