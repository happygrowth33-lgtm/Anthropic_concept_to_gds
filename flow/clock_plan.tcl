# Clock of a long block full of macros, by plan instead of one automatic tree: lines of repeaters with taps, a branch to every macro and to every
# group of flat registers, all of them made equally late in the end. The same file is PRE_CTS_TCL and POST_CTS_TCL of <block>.mk (with
# SKIP_CTS_REPAIR_TIMING = 1); CLOCK_PLAN names the file with the plan, whose commands are:
#   cp_line    <name> <from: port or line@y> {x y} {x y} ...           repeaters every cp_step um
#   cp_macro   <name> <instance/pin> <line> <y of the tap> {x y} ...    points on the way from the tap to the pin
#   cp_region  <name> <x0 y0 x1 y1> <line> <y of the tap> {x y} ...     all registers of the clock in this box, tree by clock_tree_synthesis
#   cp_through <name> <instance/pin> <port> <early ps> <line> <y> ...   a clock that only passes a macro: to arrive at the port that much earlier
#   cp_out     <name> <instance/pin> <port> {x y} {x y} ...             from the output pin of a macro over these points to the port, with repeaters
#   cp_beside  <name> <port> <other port>                               the way of a cp_out gets delay cells until both ports have the same time
# CLOCK_ALSO: ports of further clocks with few registers, each gets an ordinary tree of clock_tree_synthesis.
# Before clock_tree_synthesis: lines, branches and the roots of the regions. After it: the time at which the registers of a macro tick is the
# arrival at its pin plus the depth of its own tree: from the file CLOCK_DEPTHS (lay/chan/libsum.py -d makes it out of the Liberty models),
# else max_clock_tree_path of its model. The latest branch sets the time for all, the others get delay cells.
set ::cp_step 170; set ::cp_big BUFx24_ASAP7_75t_R; set ::cp_mid BUFx12f_ASAP7_75t_R
set ::cp_slow HB4xp67_ASAP7_75t_R; set ::cp_fine BUFx4f_ASAP7_75t_R
set ::cp_block [ord::get_db_block]
if {![info exists ::cp_n]} { set ::cp_n 0; set ::cp_branches {} }

proc cp_buf {master net x y {name ""}} {                 ;# a buffer at x y driven by net; its output net
  if {$name eq ""} { set name cp_b[incr ::cp_n] }
  set i [odb::dbInst_create $::cp_block [[ord::get_db] findMaster $master] $name]
  $i setLocation [expr {int(round($x / 0.054)) * 54}] [expr {int(round($y / 0.27)) * 270}]
  $i setPlacementStatus PLACED                            ;# source type stays NONE: clock_tree_synthesis skips nets behind "clock buffers"
  set o [odb::dbNet_create $::cp_block ${name}_n]; $o setSigType CLOCK
  [$i findITerm A] connect $net; [$i findITerm Y] connect $o
  return $o
}
proc cp_walk {net pts} {                                 ;# a repeater after every step of a polyline; {x y net} of every piece, first the given net
  lassign [lindex $pts 0] x0 y0; set out [list [list $x0 $y0 $net]]; set run 0.0
  foreach p [lrange $pts 1 end] {
    lassign $p x1 y1; set len [expr {abs($x1 - $x0) + abs($y1 - $y0)}]; set at 0.0
    while {$run + $len - $at > $::cp_step} {
      set at [expr {$at + $::cp_step - $run}]; set run 0.0; set f [expr {$at / $len}]
      set x [expr {$x0 + ($x1 - $x0) * $f}]; set y [expr {$y0 + ($y1 - $y0) * $f}]
      set net [cp_buf $::cp_big $net $x $y]; lappend out [list $x $y $net]
    }
    set run [expr {$run + $len - $at}]; set x0 $x1; set y0 $y1
  }
  return $out
}
proc cp_net_at {line y} {                                ;# the net of a line that passes y: behind the last repeater before it
  set best [lindex $::cp_seg($line) 0 2]
  foreach s $::cp_seg($line) { if {$::cp_dir($line) * ($y - [lindex $s 1]) >= -0.5} { set best [lindex $s 2] } }
  return $best
}
proc cp_line {name from args} {
  if {[regexp {^(.*)@(.*)$} $from -> l y]} { set net [cp_net_at $l $y] } else { set net [[$::cp_block findBTerm $from] getNet] }
  lassign [lindex $args 0] x y
  set ::cp_dir($name) [expr {[lindex $args end 1] > $y ? 1 : -1}]
  set ::cp_seg($name) [cp_walk [cp_buf $::cp_big $net $x $y cp_l_$name] $args]
}
proc cp_iterm {what} {
  regexp {^(.*)/([^/]+)$} $what -> inst pin
  foreach i [$::cp_block getInsts] { if {[$i isBlock] && [string match $inst [string map {\\ {}} [$i getName]]]} { return [$i findITerm $pin] } }
  error "clock plan: no macro $inst"
}
proc cp_tap {name line y pts end} {                      ;# two buffers at the tap (delay cells go between them), then the way; the last net
  set x [expr {[lindex $::cp_seg($line) 0 0] - 6}]
  set n [cp_buf $::cp_mid [cp_buf $::cp_mid [cp_net_at $line $y] [expr {$x + 3}] $y cp_t_$name] $x $y cp_u_$name]
  return [lindex [cp_walk $n [list [list $x $y] {*}$pts $end]] end 2]
}
proc cp_macro {name what line y args} {
  set it [cp_iterm $what]; set b [$it getBBox]
  set n [cp_tap $name $line $y $args [list [expr {([$b xMin] + [$b xMax]) / 2000.0}] [expr {([$b yMin] + [$b yMax]) / 2000.0}]]]
  $it disconnect; $it connect $n
  lappend ::cp_branches [list macro $name $what]
}
proc cp_through {name what port early line y args} {
  cp_macro $name $what $line $y {*}$args
  lset ::cp_branches end [list through $name $what $port $early]
}
proc cp_out {name what port args} {                      ;# the port keeps its net and with it its name in the netlist, the pin of the macro gets a new one
  set it [cp_iterm $what]; set bt [$::cp_block findBTerm $port]; set last [$bt getNet]; set b [$bt getBBox]
  set n [odb::dbNet_create $::cp_block cp_o_$name]; $n setSigType CLOCK; $it disconnect; $it connect $n
  lassign [lindex $args 0] x y
  set n [cp_buf $::cp_big [cp_buf $::cp_mid $n [expr {$x + 3}] $y cp_t_$name] $x $y cp_u_$name]
  set px [expr {([$b xMin] + [$b xMax]) / 2000.0}]; set py [expr {([$b yMin] + [$b yMax]) / 2000.0}]; lassign [lindex $args end] - yy
  set end [list $px [expr {$py + ($yy > $py ? 6 : -6)}]]
  set e [cp_buf $::cp_big [lindex [cp_walk $n [concat $args [list $end]]] end 2] {*}$end cp_e_$name]
  set i [$::cp_block findInst cp_e_$name]; [$i findITerm Y] disconnect; [$i findITerm Y] connect $last; odb::dbNet_destroy $e
}
proc cp_beside {name port other} { lappend ::cp_branches [list beside $name $port $other] }
proc cp_region {name x0 y0 x1 y1 line y args} {
  set hit {}; set rest {}; set sx 0.0; set sy 0.0
  foreach f $::cp_flat {
    lassign $f it x yy
    if {$x >= $x0 && $x < $x1 && $yy >= $y0 && $yy < $y1} { lappend hit $it; set sx [expr {$sx + $x}]; set sy [expr {$sy + $yy}] } else { lappend rest $f }
  }
  set ::cp_flat $rest; set k [llength $hit]
  if {!$k} { puts "clock plan: region $name is empty"; return }
  set cx [expr {$sx / $k}]; set cy [expr {$sy / $k}]
  set n [cp_buf $::cp_big [cp_tap $name $line $y $args [list $cx $cy]] $cx $cy cp_r_$name]
  foreach it $hit { $it disconnect; $it connect $n }
  puts [format "clock plan: region %-8s %5d registers around %.0f %.0f" $name $k $cx $cy]
  lappend ::cp_branches [list region $name [$n getName]]
}

proc cp_build {port} {
  set net [[$::cp_block findBTerm $port] getNet]; set ::cp_flat {}
  foreach it [$net getITerms] {
    if {[[$it getInst] isBlock]} { continue }
    set b [[$it getInst] getBBox]; lappend ::cp_flat [list $it [expr {([$b xMin] + [$b xMax]) / 2000.0}] [expr {([$b yMin] + [$b yMax]) / 2000.0}]]
  }
  uplevel #0 source $::env(CLOCK_PLAN)
  if {[llength $::cp_flat]} { error "clock plan: [llength $::cp_flat] registers in no region, first [[[lindex $::cp_flat 0 0] getInst] getName] at [lrange [lindex $::cp_flat 0] 1 2]" }
  global_connect
  return [lmap b [lsearch -all -inline -index 0 $::cp_branches region] { lindex $b 2 }]      ;# nets for clock_tree_synthesis
}

proc cp_inner {what} {                                   ;# from the clock pin of a macro to the tick of the registers behind its other pins (typical)
  set cell [[[cp_iterm $what] getInst] getMaster]; set c [$cell getName]
  if {![array size ::cp_tree] && [info exists ::env(CLOCK_DEPTHS)] && [file exists $::env(CLOCK_DEPTHS)]} {      ;# lines "<macro> <ps>"
    set f [open $::env(CLOCK_DEPTHS)]; foreach l [split [read $f] "\n"] { if {[llength $l] >= 2} { set ::cp_tree([lindex $l 0]) [lindex $l 1] } }; close $f
  }
  if {![info exists ::cp_tree($c)]} {                                                 ;# else the latest leaf, from the Liberty model
    set f [open [glob /macros/$c/results/asap7/$c/base/${c}_typ.lib]]; set t [read $f]; close $f
    set ::cp_tree($c) [expr {[regexp {max_clock_tree_path.*?cell_rise.*?values\("([^"]+)"} $t -> v] ? $v : 0}]
  }
  return $::cp_tree($c)
}
proc cp_arrivals {} {                                    ;# clock arrival at every register and macro
  array unset ::cp_arr
  foreach p [all_registers -clock_pins] { set ::cp_arr([string map {\\ {}} [get_full_name $p]]) [get_property $p arrival_max_rise] }
}
proc cp_at {it} { set k "[string map {\\ {}} [[$it getInst] getName]]/[[$it getMTerm] getName]"; return [expr {[info exists ::cp_arr($k)] ? $::cp_arr($k) : -1}] }
proc cp_port_time {port} {                               ;# at the pin that drives the port
  set d [[[$::cp_block findBTerm $port] getNet] getFirstOutput]
  return [get_property [get_pins [string map {\\ {}} "[[$d getInst] getName]/[[$d getMTerm] getName]"]] arrival_max_rise]
}
proc cp_time {b} {                                       ;# when the registers behind a branch tick: mean, first, last; beside: how much later than the other port
  switch [lindex $b 0] {
    macro   { set t [expr {[cp_at [cp_iterm [lindex $b 2]]] + [cp_inner [lindex $b 2]]}]; return [list $t $t $t] }
    through { set t [expr {[cp_port_time [lindex $b 3]] + [lindex $b 4]}]; return [list $t $t $t] }
    beside  { set t [expr {[cp_port_time [lindex $b 2]] - [cp_port_time [lindex $b 3]]}]; return [list $t $t $t] }
  }
  set a {}; set todo [list [$::cp_block findNet [lindex $b 2]]]      ;# a region: through the buffers down to the registers
  while {[llength $todo]} {
    set todo [lassign $todo net]
    foreach it [$net getITerms] {
      if {![$it isInputSignal]} { continue }
      set v [cp_at $it]; set on [[[$it getInst] getFirstOutput] getNet]
      if {$v >= 0} { lappend a $v } elseif {$on ne "NULL"} { lappend todo $on }           ;# NULL: a dummy load of clock_tree_synthesis
    }
  }
  set a [lsort -real $a]; return [list [expr ([join $a +]) / [llength $a]] [lindex $a 0] [lindex $a end]]
}
# A delay cell HB4xp67 passes the falling edge 12 to 13 ps later than the rising one (tables of the kit, TT): eleven in a row take 140 ps from the low
# phase, and no slack shows it, because all registers take the rising edge. So inverters stand behind the delay cells, in pairs: behind each of them
# the other edge is the slow one. Of an odd number of delay cells one stays alone.
proc cp_masters {master k} {
  set l {}
  for {set i 1} {$i <= $k} {incr i} { lappend l $master; if {$master eq $::cp_slow && $i <= $k - $k % 2} { lappend l INVx1_ASAP7_75t_R } }
  return $l
}
proc cp_delay {name master k} {                          ;# k cells between the two buffers of a tap
  set tap [$::cp_block findInst cp_t_$name]; set n [[$tap findITerm Y] getNet]; set bb [$tap getBBox]
  set sinks {}; foreach it [$n getITerms] { if {[$it isInputSignal]} { lappend sinks $it } }
  foreach m [cp_masters $master $k] {
    set j [incr ::cp_n]
    set n [cp_buf $m $n [expr {[$bb xMin] / 1000.0 - 1.3 * ($j % 6)}] [expr {[$bb yMin] / 1000.0 + 0.27 * (($j / 6) % 9 - 4)}] cp_d_${name}_$j]
  }
  foreach it $sinks { $it disconnect; $it connect $n }
}
proc cp_balance {{rounds 6}} {
  set_propagated_clock [all_clocks]; set target 0
  array set each [list $::cp_slow 75.0 $::cp_fine 18.0]                                  ;# ps of a cell, rather too many; measured again after every round
  for {set r 1} {$r <= $rounds} {incr r} {
    estimate_parasitics -placement; cp_arrivals; set line {}
    foreach b [concat [lsearch -all -inline -not -index 0 $::cp_branches beside] [lsearch -all -inline -index 0 $::cp_branches beside]] {
      set n [lindex $b 1]; lassign [cp_time $b] t($n) lo hi
      if {[lindex $b 0] eq "beside"} { set t($n) [expr {$t($n) + $target}]; set lo $t($n); set hi $lo } elseif {$r == 1} { set target [expr {max($target, $t($n))}] }
      lappend line [format "%s %.0f%s" $n $t($n) [expr {$lo < $hi ? [format " (%.0f..%.0f)" $lo $hi] : ""}]]
    }
    puts "clock plan, round $r, target [format %.0f $target] ps, cells of [format "%.0f and %.0f" $each($::cp_slow) $each($::cp_fine)] ps: [join $line {, }]"
    if {[info exists what]} {                                                            ;# what the cells of the last round have brought
      set got 0.0; set k 0; foreach n [array names add] { set got [expr {$got + $t($n) - $was($n)}]; incr k $add($n) }
      if {$k} { set each($what) [expr {max(6.0, $got / $k)}] }
    }
    if {$r == $rounds} { break }
    set what [expr {$r <= 2 ? $::cp_slow : $::cp_fine}]; array unset add; array unset was
    foreach n [array names t] {
      set k [expr {int(floor(($target - $t($n)) / $each($what) + ($r <= 2 ? 0 : 0.4)))}]
      if {$k > 0} { set add($n) $k; set was($n) $t($n); cp_delay $n $what $k }
    }
    if {![array size add]} { if {$r > 2} { break }; unset what; continue }
    global_connect; detailed_placement_helper -quiet
  }
  return $target
}

if {![info exists ::cp_built]} {
  set ::cp_built 1
  set cp_more [expr {[info exists ::env(CLOCK_ALSO)] ? [lmap p $::env(CLOCK_ALSO) { [[$::cp_block findBTerm $p] getNet] getName }] : {}}]
  set ::env(CTS_ARGS) [list -clk_nets [concat [cp_build $::env(CLOCK_PORT)] $cp_more] -sink_clustering_enable]
} else {
  cp_balance
  repair_timing_helper
  detailed_placement_helper -quiet
  check_placement -placeable -verbose
  estimate_parasitics -placement
  report_metrics 4 "cts balanced"
}
