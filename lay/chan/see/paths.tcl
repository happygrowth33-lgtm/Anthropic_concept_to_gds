# Worst path of every group of endpoints: ODB, SDC, LIBS (files) from outside
foreach l $::env(LIBS) { read_liberty $l }
read_db $::env(ODB)
source /proj/flow/long_wires_rc.tcl
if {[info exists ::env(CORNER)]} {
  set ::env(IO_LATENCY) 0; source /proj/flow/constraint.sdc; set_propagated_clock [get_clocks clk]; set_input_transition 40 [all_inputs]
} else { read_sdc $::env(SDC) }
if {[info exists ::env(SPEF)]} { read_spef $::env(SPEF) } else { estimate_parasitics -placement }
if {[info exists ::env(CORNER)]} { source /proj/flow/constraint.sdc; set_propagated_clock [get_clocks clk]; set_input_transition 40 [all_inputs] }
if {[info exists ::env(WHATIF)]} {                       
  # With an ideal clock OpenSTA takes the tree inside a macro away itself, for set-up the shortest way at the end of a path (the rest up to the mean
  # tick is ours) and the longest at its start: ways that start in a macro look too fast by the difference, it is taken off below.
  unset_propagated_clock [all_clocks]; set_clock_latency 0 [all_clocks]
  set f [open /s/whatif_depths.txt]; foreach l [split [read $f] "\n"] { if {[regexp {^(\S+)\s+(\d+).*leaves (\d+) \.\. (\d+)} $l -> c d lo hi]} { set depth($c) [expr {$d - $lo}]; set spread($c) [expr {$hi - $lo}] } }; close $f
  foreach i [[ord::get_db_block] getInsts] {
    if {[$i isBlock]} { set c [[$i getMaster] getName]; puts "$c ticks $depth($c) ps after its first leaf"; set_clock_latency [expr {-$depth($c)}] [get_pins [string map {\\ {}} [$i getName]]/clk]; set late([string map {\\ {}} [$i getName]]) $spread($c) }
  }
}
if {[info exists ::env(CORNER)] && ![info exists ::env(WHATIF)]} {  ;# when it ticks at the macros and at the ports of the core dies, and how long the clock stays low there: delay cells pass its falling edge later
  puts "== clock: tick at the pin, low phase (ps of 1,000)"
  proc low_phase {pin name} { set r [get_property $pin arrival_max_rise]; set f [get_property $pin arrival_max_fall]; puts [format "%8.1f %6.1f  %s" $r [expr {1000 + $r - $f}] $name] }
  foreach i [[ord::get_db_block] getInsts] {
    if {![$i isBlock]} { continue }
    foreach t [$i getITerms] { set n [$t getNet]; if {$n ne "NULL" && [$n getSigType] eq "CLOCK" && [$t isInputSignal]} { set p "[string map {\\ {}} [$i getName]]/[[$t getMTerm] getName]"; low_phase [get_pins $p] $p } }
  }
  foreach b {pins_clk[0] pins_clk[1]} {
    set t [[ord::get_db_block] findBTerm $b]; if {$t eq "NULL"} { set t [[ord::get_db_block] findBTerm [string map {[ \\[ ] \\]} $b]] }
    if {$t ne "NULL"} { set d [[$t getNet] getFirstOutput]; low_phase [get_pins "[string map {\\ {}} [[$d getInst] getName]]/[[$d getMTerm] getName]"] "driver of port $b" }
  }
}
foreach mode {max min} {
  array unset worst; array unset count
  foreach pe [find_timing_paths -path_delay $mode -group_path_count 100000 -endpoint_path_count 1 -sort_by_slack] {
    set s [get_property $pe slack]; set e [get_full_name [get_property $pe endpoint]]; set a [get_full_name [get_property $pe startpoint]]
    set m [string map {\\ {}} [file dirname $a]]; if {$mode eq "max" && [info exists late($m)]} { set s [expr {$s - $late($m)}] }
    set g "[regsub -all {\[[0-9]+\]} [string map {\\ {}} $a] {}] -> [regsub -all {\[[0-9]+\]} [string map {\\ {}} $e] {}]"
    if {![info exists worst($g)] || $s < $worst($g)} { set worst($g) $s }; incr count($g) [expr {$s < 0}]
  }
  puts "== $mode"
  set l {}; foreach g [array names worst] { lappend l [list $worst($g) $count($g) $g] }
  foreach r [lrange [lsort -real -index 0 $l] 0 $::env(TOPN)] { puts [format "%8.1f %5d  %s" {*}$r] }
}
if {[info exists ::env(WHATIF)]} {                       ;# above only the worst start of every endpoint is seen: here once more from every core, and what is left without the others
  foreach i [[ord::get_db_block] getInsts] {
    if {![$i isBlock]} { continue }
    set n [string map {\\ {}} [$i getName]]; array unset worst; array unset count
    foreach pe [find_timing_paths -from [get_pins $n/clk] -path_delay max -group_path_count 100000 -endpoint_path_count 1 -sort_by_slack] {
      set s [expr {[get_property $pe slack] - $late($n)}]; if {$s > 130} { break }
      set e [regsub -all {\[[0-9]+\]} [string map {\\ {}} [get_full_name [get_property $pe endpoint]]] {}]
      set g "[regsub -all {\[[0-9]+\]} [string map {\\ {}} [get_full_name [get_property $pe startpoint]]] {}] -> $e"
      if {![info exists worst($g)] || $s < $worst($g)} { set worst($g) $s }; incr count($g) [expr {$s < 0}]
    }
    puts "== from $n"; set l {}; foreach g [array names worst] { lappend l [list $worst($g) $count($g) $g] }
    foreach r [lrange [lsort -real -index 0 $l] 0 24] { puts [format "%8.1f %5d  %s" {*}$r] }
  }
}
if {[info exists ::env(PATH_TO)]} { foreach p $::env(PATH_TO) { report_checks -path_delay max -to $p -fields {slew cap net} -format full_clock_expanded -digits 1 } }
puts "== slew, load"; with_output_to_variable v { report_check_types -max_slew -max_capacitance -violators }; puts $v
foreach l [split $v "\n"] {                                  ;# what drives these pins, over which wire
  if {![string match "*VIOLATED*" $l]} { continue }
  set p [get_pins -quiet [lindex $l 0]]; if {$p eq ""} { continue }
  set n [lindex [get_nets -of_objects $p] 0]; set d [get_pins -quiet -of_objects $n -filter "direction==output"]
  set b [[sta::sta_to_db_net $n] getTermBBox]
  puts "  [lindex $l 0]: net [get_full_name $n], driver [get_full_name [lindex $d 0]], [expr {([$b xMax] - [$b xMin] + [$b yMax] - [$b yMin]) / 1000.0}] um"
}
exit
