# Hold the saved CTS placement and SDC fixed, change the existing valid drivers on lanes 1 and 2.
set fh [open /tmp/code/lane_sta.tcl r]
set source_text [read $fh]
close $fh
set hook {read_db $home/4_cts.odb}
if {[string first $hook $source_text] < 0} {error "unknown STA preamble"}
set idx [string first {set_propagated_clock [get_clocks clk]} $source_text]
if {$idx < 0} {error "unknown propagated clock preamble"}
eval [string map [list $hook {read_db /tmp/selected/lane_clock.odb}] [string range $source_text 0 [expr {$idx-1}]]]
if {$variant ne "r2" || [llength [$block getInsts]]!=38290} {error "wrong trial"}
set_propagated_clock [get_clocks clk]
set origin BUFx24_ASAP7_75t_R
foreach i {1 2} expected {wire1584 wire1583} {
  set name [lindex [lsort $lanes] $i]
  set sink [[$block findInst $name] findITerm r_valid]
  set output($i) [$sink getNet]
  set driver($i) [[$output($i) getFirstOutput] getInst]
  set input($i) [[$driver($i) findITerm A] getNet]
  set source [$input($i) getFirstOutput]
  if {[$driver($i) getName] ne $expected || [[$driver($i) getMaster] getName] ne $origin} {error "unexpected driver"}
  if {[[$source getInst] getName] ne "u_link" || [string map {\\ {}} [[$source getMTerm] getName]] ne [format {r_valid[%d]} $i]} {error "unexpected source"}
  set bbox [$driver($i) getBBox]
  set pos($i) [list [$bbox xMin] [$bbox yMin] [$driver($i) getOrient]]
  puts "DRIVE_PATH $i $expected $pos($i) [$input($i) getName] [$output($i) getName]"
}
set initial [[ord::get_db] findMaster $origin]
proc test_drive {one two tag} {
  global driver input output pos initial block
  foreach i {1 2} strength [list $one $two] {
    set master [[ord::get_db] findMaster BUFx[set strength]_ASAP7_75t_R]
    if {$master eq "NULL"} {error "missing drive $strength"}
    if {[$master getWidth]>[$initial getWidth] || [$master getHeight]!=[$initial getHeight]} {error "size mismatch"}
    set inst $driver($i)
    if {[$inst getMaster] ne $master} {
      $inst swapMaster $master
      $inst setLocation {*}[lrange $pos($i) 0 1]
    }
    set box [$inst getBBox]
    if {[list [$box xMin] [$box yMin] [$inst getOrient]] ne $pos($i)} {error "cell moved"}
    if {[$inst getMaster] ne $master || [[$inst findITerm A] getNet] ne $input($i) || [[$inst findITerm Y] getNet] ne $output($i)} {error "bad data connection"}
    foreach name {VDD VSS} {
      if {[[[$inst findITerm $name] getNet] getName] ne $name} {error "bad supply"}
    }
  }
  estimate_parasitics -placement
  puts "DRIVE_TEST $tag $one $two"
  foreach mode {max min} {
    report_worst_slack -$mode -digits 4
    report_tns -$mode -digits 4
    set actual {}
    foreach path [find_timing_paths -to [get_pins *u_lane/r_valid] -path_delay $mode -group_path_count 16 -endpoint_path_count 1 -sort_by_slack] {
      set to [string map {\\ {}} [get_full_name [get_property $path endpoint]]]
      if {![regexp {lane\[(\d)\]\.u_lane/r_valid$} $to -> lane]} {error "unexpected path"}
      set actual [dict set actual $lane [format %.5f [get_property $path slack]]]
    }
    if {[dict size $actual]!=4} {error "missing lane"}
    puts "DRIVE_SLACK $mode [dict get $actual 0] [dict get $actual 1] [dict get $actual 2] [dict get $actual 3]"
  }
  puts "DRIVE_ELECTRICAL"
  report_check_types -max_slew -max_capacitance -max_fanout -violators -digits 4
  puts "DRIVE_DONE $tag"
}
if {[info exists ::env(SAVE_ONE)]} {
  test_drive $::env(SAVE_ONE) $::env(SAVE_TWO) selected
  write_db /work/resized.odb
} else {
  test_drive 24 24 original
  foreach strength {16f 12f 10 8 6f 4f 3 2} {
    if {[[ord::get_db] findMaster BUFx[set strength]_ASAP7_75t_R] eq "NULL"} {continue}
    test_drive $strength $strength sweep_$strength
  }
  test_drive 24 24 restore
}
puts "RESIZE_COMPLETE"
