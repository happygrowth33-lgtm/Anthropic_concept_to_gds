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
# Of the two registers of link_clk only `fall` makes the rising edge, the one that takes the words; without this line the way through `rise` counts, too.
foreach t {a b} { set_disable_timing -from CLK -to QN [get_cells [set rise_$t]] }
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
# both directions are the same layout, turned: every wire by itself only from a to b, all pins behind them in both
foreach m {max min} {
  set worst {}; set none {}
  foreach w $wires_a {
    lassign $w port pin
    set p [find_timing_paths -path_delay $m -through [get_pins $pin] -to [get_clocks way_a]]
    if {![llength $p]} { lappend none $port; continue }
    set x [get_property [lindex $p 0] slack]; lappend worst [list $x $port]; set slack($m,$port) $x
  }
  set worst [lsort -real -index 0 $worst]
  set names {}; foreach x [lrange $worst 0 3] { lappend names "[lindex $x 1] [format %.0f [lindex $x 0]]" }
  set d {}; foreach x $worst { if {[string match "lo_d*" [lindex $x 1]]} { lappend d [lindex $x 0] } }
  say a->b $m wires [llength $worst] of [llength $wires_a] slack [format "%.0f to %.0f ps" [lindex $worst 0 0] [lindex $worst end 0]], data alone [format "%.0f to %.0f ps" [lindex $d 0] [lindex $d end]], worst: [join $names ", "]
  if {[llength $none]} { incr bad; say a->b $m NOT CHECKED $none }
}
# the two bits that have a meaning by themselves: the valid bit opens the clock gates of the queue, the credit goes into the ring
foreach {p name} {lo_v "valid bit" lo_cr credit} { say a->b $name: set-up slack [format %.0f $slack(max,$p)] ps, hold slack [format %.0f $slack(min,$p)] ps }
set eye {}; foreach w $wires_a { set p [lindex $w 0]; if {[string match "lo_d*" $p] && [info exists slack(max,$p)] && [info exists slack(min,$p)]} { lappend eye [expr {$slack(max,$p) + $slack(min,$p)}] } }
set eye [lsort -real $eye]; say a->b set-up and hold slack of a data wire together, the least [format %.0f [lindex $eye 0]] ps, the most [format %.0f [lindex $eye end]] ps
foreach t {a b} {
  set o $to($t)
  foreach m {max min} {
    set a [sorted [find_timing_paths -path_delay $m -from [get_clocks clk_$t] -to [get_clocks way_$t] -group_path_count 100000 -endpoint_path_count 1]]
    say $t->$o $m pins [llength $a] [worst $a]; if {![llength $a]} { incr bad }
  }
  # crossings
  set q {}; foreach p [find_timing_paths -path_delay max -from [get_clocks way_$t] -to [get_clocks clk_$o] -group_path_count 100000 -endpoint_path_count 1] {
    if {[lsearch [set run_$o] [get_full_name [get_property $p endpoint]]] < 0} { lappend q $p } }
  set a [sorted $q]; say $t->$o crossing pins [llength $a] [worst $a] of 1200; if {![llength $a]} { incr bad }
  set a [sorted [find_timing_paths -path_delay max -from [get_clocks way_$t] -to [get_pins [set run_$o]]]]
  say $t->$o start of the ring pins [llength $a] [worst $a] of 200; if {![llength $a]} { incr bad }
  foreach m {max min} { set a [sorted [find_timing_paths -path_delay $m -from [get_clocks clk_$o] -to [get_clocks clk_$o] -group_path_count 100000 -endpoint_path_count 1]]; say inside $o $m pins [llength $a] [worst $a] }
}
say wires that were not checked: $bad
puts "---- the slowest wire against its clock, set-up"; report_checks -path_delay max -from [get_clocks clk_a] -to [get_clocks way_a] -format full_clock_expanded -digits 1 -fields {slew cap}
puts "---- the fastest wire against its clock, hold";   report_checks -path_delay min -from [get_clocks clk_a] -to [get_clocks way_a] -format full_clock_expanded -digits 1 -fields {slew cap}
puts "---- the longest way out of the queue";           report_checks -path_delay max -from [get_clocks way_a] -to [get_clocks clk_b] -format full_clock_expanded -digits 1
puts "---- slews and loads"; report_check_types -max_slew -max_cap -violators
exit [expr {$bad > 0}]
