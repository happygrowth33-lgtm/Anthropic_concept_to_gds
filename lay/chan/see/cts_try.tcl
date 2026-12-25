# The clock plan on a placed database without the legaliser: do its commands run, when does the clock arrive, how long does it stay low. /gp/ways.odb -> /gp/clock.odb
foreach l $::env(LIBS) { read_liberty $l }
read_db /gp/ways.odb
source /proj/flow/long_wires_rc.tcl
set ::env(DESIGN_NAME) hbf_base_die_ch; set ::env(CLK_PS) 1000; set ::env(CLK_PORT) lclk; set ::env(IO_LATENCY) 1850; source /proj/flow/constraint.sdc
proc log_cmd {args} { uplevel 1 $args }; proc detailed_placement_helper {args} {}; proc report_metrics {args} {}; proc repair_timing_helper {args} {}; proc check_placement {args} {}
set ::env(CLOCK_PORT) lclk; set ::env(CLOCK_ALSO) refclk; set ::env(CLOCK_PLAN) /proj/flow/hbf_base_die_ch_clock.tcl; set ::env(CLOCK_DEPTHS) /proj/flow/hbf_base_die_ch_depths.txt
source /proj/flow/clock_plan.tcl
clock_tree_synthesis {*}$::env(CTS_ARGS)
source /proj/flow/clock_plan.tcl
proc low_phase {pin name} { set r [get_property $pin arrival_max_rise]; set f [get_property $pin arrival_max_fall]; puts [format "%8.1f %6.1f  %s" $r [expr {1000 + $r - $f}] $name] }
puts "== tick, low phase"
foreach i [[ord::get_db_block] getInsts] {
  if {![$i isBlock]} { continue }
  foreach t [$i getITerms] { set n [$t getNet]; if {$n ne "NULL" && [$n getSigType] eq "CLOCK" && [$t isInputSignal]} { set p "[string map {\\ {}} [$i getName]]/[[$t getMTerm] getName]"; low_phase [get_pins $p] $p } }
}
foreach p {pins_clk[0] pins_clk[1]} { set d [[[[ord::get_db_block] findBTerm $p] getNet] getFirstOutput]; low_phase [get_pins "[string map {\\ {}} [[$d getInst] getName]]/[[$d getMTerm] getName]"] "driver of $p: [[$d getInst] getName]" }
puts "[llength [lsearch -all -inline [lmap i [[ord::get_db_block] getInsts] { $i getName }] cp_*]] cells of the clock plan"
write_db /gp/clock.odb
exit
