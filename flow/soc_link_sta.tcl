# Timing of a real link: two routed tiles that touch (soc_link_pair.py), each with its own clock, at one corner. Called by soc_link_sta.sh.
# Every wire is checked against the clock that travels with it. A missing clock reads as "met", so the checked pins are counted, and a number that is not the
# expected one is an error.
set corner $::env(CORNER); set period 1000.0
set plat /OpenROAD-flow-scripts/flow/platforms/asap7; set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
read_lef $plat/lef/asap7_tech_1x_201209.lef; read_lef $plat/lef/asap7sc7p5t_28_R_1x_220121a.lef
read_verilog /out/pair.v
link_design pair
read_spef /out/pair.spef
source /out/pair.tcl
proc say {args} { puts "LINK $::corner [join $args " "]" }
array set to {a b b a}
foreach t {a b} {
  create_clock -name clk_$t -period $period [get_ports clk_$t]
  # the clock leaves in the middle of the data; it comes out of the gate behind the two registers of link_clk
  create_generated_clock -name way_$t -source [get_ports clk_$t] -divide_by 1 -invert [get_pins [set lo_clk_$t]]
}
set_propagated_clock [all_clocks]
set_input_transition 40 [all_inputs]
set_false_path -from [get_ports {rst_ni_* start_*}]
foreach t {a b} {
  set o $to($t)                                                        ;# t sends, o receives
  # from the queue and the ring into the clock of the receiver; the wire that starts the ring; nothing else crosses
  set_max_delay 1200 -ignore_clock_latency -from [get_clocks way_$t] -to [get_clocks clk_$o]
  set_max_delay 200 -ignore_clock_latency -from [get_clocks way_$t] -to [get_pins [set run_$o]]
  set_false_path -hold -from [get_clocks way_$t] -to [get_clocks clk_$o]
  set_false_path -from [get_clocks clk_$o] -to [get_clocks way_$t]       ;# reset of the registers behind the arriving clock
  set_false_path -from [get_clocks clk_$t] -to [get_clocks clk_$o]
}
proc worst {a} { expr {[llength $a] ? "worst [format %.0f [lindex $a 0]] ps" : "NONE"} }
proc sorted {paths} { set a {}; foreach p $paths { lappend a [get_property $p slack] }; return [lsort -real $a] }
set bad 0
foreach t {a b} {
  set o $to($t); set wires [set wires_$t]
  foreach m {max min} {
    # each wire by itself
    set worst {}; set none {}
    foreach w $wires {
      lassign $w port pin
      set p [find_timing_paths -path_delay $m -through [get_pins $pin] -to [get_clocks way_$t]]
      if {![llength $p]} { lappend none $port } else { lappend worst [get_property [lindex $p 0] slack] }
    }
    set worst [lsort -real $worst]
    say $t->$o $m wires [llength $worst] of [llength $wires] slack [format "%.0f to %.0f ps" [lindex $worst 0] [lindex $worst end]]
    if {[llength $none]} { incr bad; say $t->$o $m NOT CHECKED $none }
    # all pins behind them
    set a [sorted [find_timing_paths -path_delay $m -from [get_clocks clk_$t] -to [get_clocks way_$t] -group_path_count 100000 -endpoint_path_count 1]]
    say $t->$o $m pins [llength $a] [worst $a]
  }
  # crossings
  set a [sorted [find_timing_paths -path_delay max -from [get_clocks way_$t] -to [get_clocks clk_$o] -group_path_count 100000 -endpoint_path_count 1]]
  say $t->$o crossing pins [llength $a] [worst $a] of 1200; if {![llength $a]} { incr bad }
  set a [sorted [find_timing_paths -path_delay max -from [get_clocks way_$t] -to [get_pins [set run_$o]]]]
  say $t->$o start of the ring pins [llength $a] [worst $a] of 200
  if {![llength $a]} { incr bad }
  foreach m {max min} { set a [sorted [find_timing_paths -path_delay $m -from [get_clocks clk_$o] -to [get_clocks clk_$o] -group_path_count 100000 -endpoint_path_count 1]]; say inside $o $m pins [llength $a] [worst $a] }
}
say wires that were not checked: $bad
puts "---- the slowest wire against its clock, set-up"; report_checks -path_delay max -from [get_clocks clk_a] -to [get_clocks way_a] -format full_clock_expanded -digits 1 -fields {slew cap}
puts "---- the fastest wire against its clock, hold";   report_checks -path_delay min -from [get_clocks clk_a] -to [get_clocks way_a] -format full_clock_expanded -digits 1 -fields {slew cap}
puts "---- the longest way out of the queue";           report_checks -path_delay max -from [get_clocks way_a] -to [get_clocks clk_b] -format full_clock_expanded -digits 1
puts "---- slews and loads"; report_check_types -max_slew -max_cap -violators
exit [expr {$bad > 0}]
