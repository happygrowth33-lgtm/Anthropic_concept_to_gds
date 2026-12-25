# For a clock plan (clock_plan.tcl), sourced by its CLOCK_PLAN file: delay cells with inverters between them. HB4xp67 passes a falling edge about
# 12 ps later than a rising one (TT, measured on npu_spine with extracted wires): 33 of them in a row leave 77 ps of the 500 in which the clock is
# low. Behind every inverter the other edge is the slow one; so the inverters come in pairs, and of an odd number of delay cells one stays alone.
proc cp_masters {master k} {
  set l {}
  for {set i 1} {$i <= $k} {incr i} { lappend l $master; if {$master eq $::cp_slow && $i <= $k - $k % 2} { lappend l INVx1_ASAP7_75t_R } }
  return $l
}
proc cp_delay {name master k} {                          ;# as in clock_plan.tcl, with these cells
  set tap [$::cp_block findInst cp_t_$name]; set n [[$tap findITerm Y] getNet]; set bb [$tap getBBox]
  set sinks {}; foreach it [$n getITerms] { if {[$it isInputSignal]} { lappend sinks $it } }
  foreach m [cp_masters $master $k] {
    set j [incr ::cp_n]
    set n [cp_buf $m $n [expr {[$bb xMin] / 1000.0 - 1.3 * ($j % 6)}] [expr {[$bb yMin] / 1000.0 + 0.27 * (($j / 6) % 9 - 4)}] cp_d_${name}_$j]
  }
  foreach it $sinks { $it disconnect; $it connect $n }
}
