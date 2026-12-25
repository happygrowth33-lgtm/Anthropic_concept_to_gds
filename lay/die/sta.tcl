# Timing between the parts of the die at one corner (sta.sh, sta.py). Lines "ROW <corner> | between | what | ..." in ps:
#   slack      both neighbours have a layout: set-up slack and hold slack
#   arrives    the receiver is cut off: earliest and latest arrival after the edge of the clock that crosses at the same place;
#              for a clock after its edge at the pin where it begins
#   allowed    the sender is cut off: from when to when after that edge its signal may change
#   way only   nothing but wires and repeaters: the delay from pin to pin
# Clocks arrive as they really do (trees and wires of the layouts), no margin is taken off.
set c $::env(CORNER); set REF [expr {[info exists ::env(REF_PS)] ? $::env(REF_PS) : 10000}]; set T 1000
source groups.tcl
read_lef /OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7_tech_1x_201209.lef
foreach m $have { read_liberty ${m}_$c.lib; read_lef $m.lef }
read_verilog die.v; link_design die_sta; if {$wires} { read_spef die.spef }
proc has {i} { expr {[lsearch $::inst $i] >= 0} }
proc cut {i port {from 0} {n 0}} {                                  ;# ports of the netlist at the bits from.. of a port whose neighbour is cut off
  if {![info exists ::P($i,$port)]} { return {} }
  set l $::P($i,$port); return [get_ports [expr {$n ? [lrange $l $from [expr {$from + $n - 1}]] : $l}]]
}
proc pin {i port {bit -1}} { return [get_pins [expr {$bit < 0 ? "$i/$port" : "$i/$port\[$bit\]"}]] }
proc row {args} { puts "ROW $::c | [join $args { | }]" }
proc slack {delay args} { set p [lindex [find_timing_paths -path_delay $delay {*}$args] 0]; return [expr {$p eq "" ? "" : round([get_property $p slack])}] }
set limits {}                                                       ;# {between what kind period from/through/to ports or pins}
proc limit {between what kind period args} { lappend ::limits [list $between $what $kind $period $args] }

# a clock that crosses at a port or pin of its own: signals of a cut-off neighbour are counted from there
proc clock_at {name source where} { create_generated_clock -name $name -source $source -divide_by 1 $where; return $name }
proc sender   {clk ports} { if {[llength $ports]} { set_input_delay  0 -clock $clk $ports } }
proc receiver {clk ports} { if {[llength $ports]} { set_output_delay 0 -clock $clk $ports } }

# when a clock is at a pin of a macro: told with the results, all trees are propagated then
set clocks {}
proc tell_clock {between what pin} { lappend ::clocks [list $between $what $pin] }

# ---------------------------------------------------------------- lclk: PHY - band - strip, two channels per band. Without a strip both
# directions are plain delays from pin to pin.
set main {}
for {set m 0} {$m < 4} {incr m} {
  if {![has band$m]} { continue }
  foreach j {0 1} {
    set K [expr {2 * $m + ($m % 2 ? $j : 1 - $j)}]; set at "channel $K from the middle"
    create_clock -name l$m$j -period $T [cut band$m p_lclk $j 1]; lappend main l$m$j
    tell_clock "lclk, PHY > strip" $at band$m/s_lclk\[$j\]
    foreach {p s w name} {p_pl_data s_pl_data 2048 data p_pl s_pl 46 control} {
      set in [cut band$m $p [expr {$j * $w}] $w]; sender l$m$j $in
      if {[has strip$K]} { limit "PHY > strip" "$at, $name" allowed $T -from $in; continue }
      set out [cut band$m $s [expr {$j * $w}] $w]; receiver l$m$j $out; limit "PHY > strip, way only" "$at, $name" arrives $T -from $in -to $out
    }
    foreach {p s w name} {p_lp_data s_lp_data 2048 data p_lp s_lp 44 control} {
      set out [cut band$m $p [expr {$j * $w}] $w]; receiver l$m$j $out
      if {[has strip$K]} { limit "strip > PHY" "$at, $name" arrives $T -to $out; continue }
      set in [cut band$m $s [expr {$j * $w}] $w]; sender l$m$j $in; limit "strip > PHY, way only" "$at, $name" arrives $T -from $in -to $out
    }
  }
}

# ---------------------------------------------------------------- the way to the core dies below the first strip
set DOWN {ni_data ni nd ni_valid nd_valid}; set CMD {nc nc_valid}; set UP {nq_data nq_valid np_data np_idle np_fail nr_ready nc_ready}
proc names {i ports} { set l {}; foreach p $ports { lappend l {*}[expr {$p in {ni nd nc} || [string match *_data $p] || $p in {np_idle np_fail} ? "$i/u_$p\[*\]" : "$i/u_$p"}] }; return $l }
if {[has step00]} {
  foreach h {0 1} {
    if {[has strip0]} { clock_at p$h [pin strip0 lclk] [pin strip0 pins_clk $h] } else { create_clock -name p$h -period $T [cut step${h}0 clk] }
    lappend main p$h
    for {set k 0} {$k < 4} {incr k} { clock_at o$h$k [pin step$h$k clk] [pin step$h$k clk_o]; lappend main o$h$k }
    foreach {name group} [list down $DOWN commands $CMD] {
      set in {}; set out {}
      foreach g $group { lappend in {*}[cut step${h}0 u_$g]; lappend out {*}[cut step${h}3 d_$g] }
      if {[has strip0]} { limit "strip > registers" "core-die channel $h, $name" slack $T -through [get_pins [names step${h}0 $group]]
      } else { sender p$h $in; limit "strip > registers" "core-die channel $h, $name" allowed $T -from $in }
      receiver o${h}3 $out; limit "registers > core dies" "core-die channel $h, $name" arrives $T -to $out
      for {set k 0} {$k < 3} {incr k} { limit "registers $k > [expr {$k + 1}]" "core-die channel $h, $name" slack $T -through [get_pins [names step$h[expr {$k + 1}] $group]] }
    }
    set in {}; set out {}
    foreach g $UP { lappend in {*}[cut step${h}3 d_$g]; lappend out {*}[cut step${h}0 u_$g] }
    sender o${h}3 $in; limit "core dies > registers" "core-die channel $h" allowed $T -from $in
    if {[has strip0]} { limit "registers > strip" "core-die channel $h" slack $T -through [get_pins [names step${h}0 $UP]]
    } else { receiver p$h $out; limit "registers > strip" "core-die channel $h" arrives $T -to $out }
    for {set k 0} {$k < 3} {incr k} { limit "registers [expr {$k + 1}] > $k" "core-die channel $h, up" slack $T -through [get_pins [names step$h[expr {$k + 1}] $UP]] }
  }
}

# ---------------------------------------------------------------- reference clock: always-on part - bands - strips. What goes to a strip leaves
# with the falling edge; what comes back ends in synchronisers, so there is no limit, its way is only told. A strip gets 9 of the 10 bits
# of cmd_t, the tenth goes to its PHY.
set refs {}
if {[has aon]} { create_clock -name ref -period $REF [cut aon clk]; set first [pin aon r_all 42]
} elseif {[has band0]} {
  create_clock -name ref -period $REF [cut band0 m_all 42 1]; set first [cut band0 m_all 42 1]
  set_input_delay 0 -clock ref -clock_fall [concat [cut band0 m_all 0 42] [cut band0 m_cmd]]
}
if {[info exists first]} { lappend refs ref }
for {set m 0} {$m < 4 && [llength $refs]} {incr m} {
  if {![has band$m]} { break }                                      ;# the chain of bands ends at the first gap
  foreach j {0 1} {
    set K [expr {2 * $m + ($m % 2 ? $j : 1 - $j)}]; set at "channel $K from the middle"
    tell_clock "reference clock > strip" $at band$m/s_all\[[expr {42 + 43 * $j}]\]
    if {[has strip$K]} { limit "always-on > strip" $at slack $REF -to [get_pins strip$K/*] -from [get_clocks ref*]; continue }
    lappend refs [clock_at r$K $first [cut band$m s_all [expr {42 + 43 * $j}] 1]]
    set out [concat [cut band$m s_all [expr {43 * $j}] 42] [cut band$m s_cmd [expr {9 * $j}] 9]]; receiver r$K $out
    limit "always-on > strip" $at arrives $REF -to $out
    if {![has aon]} {
      set in [cut band$m s_rsp [expr {61 * $j}] 61]; sender ref $in; set back [cut band0 m_rsp [expr {61 * $K}] 61]; receiver ref $back
      limit "strip > always-on, way only" $at arrives $REF -from $in -to $back
    }
  }
}
set_propagated_clock [all_clocks]
if {[llength $refs] && [llength $main]} { set_clock_groups -asynchronous -group [get_clocks $refs] -group [get_clocks $main] }

# ---------------------------------------------------------------- results
foreach l $clocks {
  lassign $l between what pin; set p [get_pins $pin]
  row $between $what arrives "[expr {round([get_property $p arrival_min_rise])}] .. [expr {round([get_property $p arrival_max_rise])}]"
}
foreach l $limits {
  lassign $l between what kind period q
  if {[llength [lindex $q end]] == 0} { continue }
  set s [slack max {*}$q]; set h [slack min {*}$q]
  if {$s eq "" && $h eq ""} { row $between $what "no path"; continue }
  switch $kind {
    slack   { row $between $what $kind "set-up $s" "hold $h" }
    arrives { row $between $what $kind "$h .. [expr {$period - $s}]" }
    allowed { row $between $what $kind "[expr {-$h}] .. $s" }
  }
}
# edges and loads where two parts touch: no part sees them in its own sign-off. Limits from the models (320 ps). Ports of the netlist drive nothing.
foreach {what flag} {slews -max_slew loads -max_capacitance} {
  report_check_types $flag -violators -digits 1 > violators_$c.txt
  set f [open violators_$c.txt]; set n 0; set worst 0; set where ""
  while {[gets $f l] >= 0} {
    if {![regexp {^(\S+/\S+)\s+([\d.]+)\s+([\d.]+)\s+(-[\d.]+)} $l - pin lim val sl]} { continue }
    incr n; if {$sl < $worst} { set worst $sl; set where "$pin $val of $lim" }
  }
  close $f; file rename -force violators_$c.txt violators_${what}_$c.txt
  row "at the pins between the parts" "$what over the limit" $what "$n[expr {$n ? ", worst $where" : ""}]"
}
if {[info exists ::env(SHOW)] && $::env(SHOW) ne ""} {              ;# SHOW="<pin> ..." sta.sh TT: worst paths through these pins, in the log
  foreach p $::env(SHOW) { foreach d {max min} { puts "SHOW $p $d"; report_checks -path_delay $d -through [get_pins $p] -format full_clock_expanded -digits 1 } }
}
