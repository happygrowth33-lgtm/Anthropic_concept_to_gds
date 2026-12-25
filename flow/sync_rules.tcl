# Timing rules between two clocks that have nothing to do with each other. Every crossing of the base die goes through a module hbf_sync*
# (tb/hbf_die/cdc.py checks it), so this is enough:   source /proj/flow/sync_rules.tcl; sync_rules <clock> <clock>
#  - levels and toggles end in the first flip-flop of an hbf_sync_ff (register `meta`): any edge may catch them, no time is checked
#  - numbers (hbf_sync_bus, hbf_sync_req) leave together with their toggle and are copied two periods of the reader after the first
#    flip-flop has caught it. They get one period of the reader for their way; the other one is reserve
#  - hold is never checked
# set_clock_groups -asynchronous would switch off the second rule as well: a bit of a number that comes too late would never be noticed.
proc sync_rules {a b} {
  foreach {from to} [list $a $b $b $a] {
    set_max_delay -ignore_clock_latency -from [get_clocks $from] -to [get_clocks $to] [get_property [get_clocks $to] period]
    set_false_path -hold -from [get_clocks $from] -to [get_clocks $to]
  }
  set first [get_pins -quiet -hierarchical *meta\$_DFF*/D]
  if {[llength $first]} { set_false_path -to $first }
  puts "sync_rules $a $b: [llength $first] synchronised bits"
}
