# Which course of the clock along the core do the ways allow? Every register and macro of a placed core ticks at a time that depends only on its height
# (macros get the clock earlier by the depth of their own tree, clock gates 60 ps earlier); then set-up and hold between registers, for several courses.
set ::env(NOLAT) 1; source /read/paths_head.tcl
set block [ord::get_db_block]
array set depth {hbf_rd_port 181 hbf_rd_dir 151 hbf_ecc_dec 243}
set pts {}
proc add_pin {it early} { set b [$it getBBox]; lappend ::pts [list "[string map {\\ {}} [[$it getInst] getName]]/[[$it getMTerm] getName]" [expr {([$b xMin] + [$b xMax]) / 2000.0}] [expr {([$b yMin] + [$b yMax]) / 2000.0}] $early] }
foreach it [[$block findNet clk] getITerms] {
  set i [$it getInst]; set m [[$i getMaster] getName]
  if {[$i isBlock]} { add_pin $it [expr {[info exists depth($m)] ? $depth($m) : 0}]; continue }
  if {![string match ICG* $m]} { add_pin $it 0; continue }
  add_pin $it 60
  foreach j [[[$i getFirstOutput] getNet] getITerms] { if {[$j isInputSignal]} { add_pin $j 0 } }
}
puts "[llength $pts] clock pins"
set pins {}; foreach p $pts { lappend pins [get_pins [lindex $p 0]] }
set_false_path -from [all_inputs -no_clocks]; set_false_path -to [all_outputs]
proc kind {p} { set n [get_full_name $p]; regsub -all {\\} $n {} n; regsub {/[A-Za-z]+$} $n {} n; regsub {\$_DFF.*$} $n {} n; regsub {_reg.*$} $n {} n; regsub -all {\[\d+\]} $n {[]} n; regsub -all {\d+} $n {#} n; return $n }
proc look {name mode} {
  array set c {}; array set w {}; array set e {}
  foreach p [find_timing_paths -path_delay $mode -group_path_count 20000 -endpoint_path_count 1 -slack_max 0] {
    set s [get_property $p slack]; set k "[kind [get_property $p startpoint]] -> [kind [get_property $p endpoint]]"
    if {![info exists c($k)]} { set c($k) 0; set w($k) 0 }; incr c($k); if {$s < $w($k)} { set w($k) $s }
  }
  set rows {}; foreach k [array names c] { lappend rows [list $w($k) $c($k) $k] }
  foreach r [lrange [lsort -real -index 0 $rows] 0 [expr {$mode eq "max" ? 9 : 3}]] { puts [format "PROF    %-4s %8.1f ps %5d  %s" $mode [lindex $r 0] [lindex $r 1] [lindex $r 2]] }
}
# courses: name, time as a function of the height y (um); 935 is the middle band, 250 the lower band, 1690 the upper one
foreach {name f} [list \
  flat   {0} \
  V57    {0.57 * abs($y - 935)} \
  V30    {0.30 * abs($y - 935)} \
  up57   {0.57 * $y} \
  up30   {0.30 * $y} \
  half57 {$y > 935 ? 0.57 * ($y - 935) : 0} \
  down57 {-0.57 * $y} ] {
  if {[info exists ::env(ONLY)] && [lsearch $::env(ONLY) $name] < 0} { continue }
  foreach p $pts pin $pins { lassign $p n x y early; set_clock_latency [expr "1100 + ($f) - $early"] $pin }
  puts [format "PROF %-7s set-up WNS %8.1f TNS %9.1f ns   hold WNS %8.1f TNS %9.1f ns" $name [worst_slack -max] [expr {[total_negative_slack -max] / 1000}] [worst_slack -min] [expr {[total_negative_slack -min] / 1000}]]
  look $name max; look $name min
}
exit
