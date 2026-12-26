# soc_links.tcl: how the links between tiles are timed inside one tile (docs/design/mesh.md, section "Timing of a link").
#   soc_link_in  <name> <clock port> <data ports>     what comes from the neighbour, with his clock
#   soc_link_out <name> <clock port> <data ports>     what goes to him, with ours, inverted
#   soc_crossings <list of names>                     from the arriving clocks into our own
# LINK_HALF: how far a wire may be from its clock at the border of the tile, in ps, early or late; the neighbour has the same, so 2 x 225 = 450 for the link.
# Every wire is checked against the clock that travels with it. Nothing here is a clock group: a group would take the checks of the crossings away
# without a word. The number of checked pins has to be counted (flow/soc_link_sta.tcl does), because a missing clock reads as "met".
set link_half [expr {[info exists ::env(LINK_HALF)] && $::env(LINK_HALF) ne "" ? $::env(LINK_HALF) : 225}]
set half [expr {$clk_period / 2.0}]
# The valid bit opens the clock gates of the queue, a data bit only meets a register. So the valid bit has to leave the sending tile sooner (valid_out behind its
# clock), and the receiving tile gets its gates ready for one that is as late as valid_in. With the same shares as for the data the first layout trial met every
# limit at the typical corner, with weak gates, and the link missed the slow corner by 39 ps.
set valid_out 90
set valid_in  400
proc soc_valid {ports} {
  set l {}
  foreach p $ports { if {[regexp {(^|_)l[io]_v(\[|$)} [string map {\\ {}} [get_full_name $p]]]} { lappend l $p } }
  if {![llength $l]} { error "soc_links: a link without a valid bit" }
  return $l
}
# bits of part k of n of a port [n-1:0][w-1:0], which synthesis writes as one vector
proc soc_part {port k n} {
  set w [expr {[llength [get_ports "$port\[*\]"]] / $n}]
  set l {}
  for {set i [expr {$k * $w}]} {$i < ($k + 1) * $w} {incr i} { lappend l "$port\[$i\]" }
  return $l
}
proc soc_link_in {name clk data} {
  global clk_period half link_half io_latency
  create_clock -name li_$name -period $clk_period $clk
  # the data change when his clock falls (it is sent inverted) and are taken when it rises
  set_input_delay -clock li_$name -clock_fall -max $link_half $data
  set_input_delay -clock li_$name -clock_fall -min [expr {-$link_half}] $data
  set_input_delay -clock li_$name -clock_fall -max $::valid_in [soc_valid $data]
}
proc soc_link_out {name clk data} {
  global half link_half
  create_generated_clock -name lo_$name -source [get_ports clk] -divide_by 1 -invert $clk
  unset_output_delay -clock io $clk          ;# a clock, no data
  set_output_delay -clock lo_$name -max [expr {$half - $link_half}] $data
  set_output_delay -clock lo_$name -min [expr {$link_half - $half}] $data
  set_output_delay -clock lo_$name -max [expr {$half - $::valid_out}] [soc_valid $data]
}
proc soc_crossings {names} {
  # the first registers of the synchroniser that starts the reading of the ring (ss_port.u_run)
  set run [get_pins -quiet "*u_run/meta*/D"]
  foreach n $names {
    # words and ring: read at least 3,020 ps less 1,760 of drift after they were written
    set_max_delay 1200 -ignore_clock_latency -from [get_clocks li_$n] -to [get_clocks clk]
    set_false_path -hold -from [get_clocks li_$n] -to [get_clocks clk]
    # what this way takes is missing at the other end of the drift: 2,000 ps - 200 - hold time
    if {[llength $run]} { set_max_delay 200 -ignore_clock_latency -from [get_clocks li_$n] -to $run }
    # the other way there is only the reset, and the registers that release it (soc_rst)
    set_false_path -from [get_clocks clk] -to [get_clocks li_$n]
  }
}
