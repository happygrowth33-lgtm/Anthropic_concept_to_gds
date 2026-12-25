# The repair of the flow sees only the corner TT. Registers behind branches of the clock that tick at different times miss their hold at SS even so (hbf_rd_core: +44 ps at
# TT, -19 at SS), others at FF. Here the other corners are measured in a second process each (clock_sched_ways.tcl), and every end that misses <want> ps gets a delay cell at its pin:
# the smallest with which its slack at TT grows by what is missing there (a delay cell takes 1.51 times as long at SS, 0.72 times at FF). Before the last placement of the step.
#   corner_hold <corners> <want>      needs clock_sched.tcl
proc corner_hold {corners want} {
  set block [ord::get_db_block]; set d [cs_measure $corners]; array set miss {}
  foreach c $corners {
    if {![file exists $d/ways_$c.min]} { puts "corner_hold: ERROR corner $c was not measured"; continue }
    set f [open $d/ways_$c.min]
    while {[gets $f l] >= 0} { lassign $l a b slack from to; if {$slack < $want} { set m [expr {($want - $slack) / [dict get {SS 1.51 FF 0.72} $c]}]; if {![info exists miss($to)] || $m > $miss($to)} { set miss($to) $m; set at($to) "$c $slack" } } }
    close $f
  }
  puts "corner_hold: [array size miss] ends miss $want ps at [join $corners { or }]"; if {![array size miss]} { return }
  foreach to [array names miss] { regexp {^(.*)/([^/]*)$} $to - i p; set pin_of($i) [concat [expr {[info exists pin_of($i)] ? $pin_of($i) : {}}] $p] }
  proc ch_slack {pin mode} { set w 1e9; foreach p [find_timing_paths -path_delay $mode -to $pin] { set w [expr {min($w, [get_property $p slack])}] }; return $w }
  set n 0
  foreach i [$block getInsts] {                                  ;# the measured names are without backslashes
    set name [string map {\\ {} { } _} [$i getName]]; if {![info exists pin_of($name)]} { continue }
    foreach p $pin_of($name) {
      set pin [get_pins -quiet "$name/$p"]; if {$pin eq ""} { set pin [get_pins "[$i getName]/$p"] }; set before [ch_slack $pin min]; set goal [expr {$before + $miss($name/$p)}]; set k 0
      while {[ch_slack $pin min] < $goal && $k < 3} {            ;# two behind each other if the largest is not enough
        incr k; incr n; set inst [sta::sta_to_db_inst [insert_buffer -buffer_cell HB1xp67_ASAP7_75t_R -load_pins $pin -buffer_name ch_hold_$n -net_name ch_net_$n]]
        foreach c {HB1xp67_ASAP7_75t_R HB2xp67_ASAP7_75t_R HB3xp67_ASAP7_75t_R HB4xp67_ASAP7_75t_R} { $inst swapMaster [[ord::get_db] findMaster $c]; if {[ch_slack $pin min] >= $goal} { break } }
      }
      set setup [ch_slack $pin max]; puts [format "corner_hold: %-60s %s; at TT hold %.1f -> %.1f, set-up now %.1f%s" $name/$p $at($name/$p) $before [ch_slack $pin min] $setup [expr {$setup < 0 ? " TOO LATE" : ""}]]
    }
  }
  global_connect; puts "corner_hold: $n delay cells"
}
