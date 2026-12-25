# Sign-off of a routed block at one corner: timing at the clock of the die, slews and loads, model for the level above,
# power busy and idle. Called by all.sh (or signoff.sh) with NODE, BLOCK, CORNER and CLK_PS set.
# CHECK_PS (default 1,000) is the period of the check, whatever period the block was laid out for. At every pin 20 % of
# it belong to the neighbour, whose clock is as late as our own tree at this corner.
set node $::env(NODE)
set block $::env(BLOCK)
set corner $::env(CORNER)
set plat /OpenROAD-flow-scripts/flow/platforms/$node
switch $node {
  asap7 {
    set l $plat/lib/NLDM/asap7sc7p5t
    set libs [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] \
      ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib]
  }
  gt3  { set libs [glob /proj/flow/platforms/gt3/lib/*.lib] }
  gt2n { set libs [glob $plat/lib/gt2_6t_*_tt_0p7v25c.lib] }
}
foreach f $libs { read_liberty $f }
# macros of ours at the same corner (their own sign-off has written the model), memories as outlines
if {[info exists ::env(MACROS)]} { foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_$corner.lib } }
foreach f [glob -nocomplain /rams/*_$corner.lib] { read_liberty $f }
set r /work/results/$node/$block/base/6_final
read_db $r.odb

proc say {k v} { puts "SIGNOFF $::env(NODE) $::env(BLOCK) $::env(CORNER) $k $v" }
# the constraints of the layout once more, with other values of CLK_PS and IO_LATENCY; the tree is real now
proc constrain {ps latency} {
  set ::env(DESIGN_NAME) $::env(BLOCK); set ::env(CLK_PS) $ps; set ::env(IO_LATENCY) $latency
  uplevel #0 source /proj/flow/constraint.sdc
  set_propagated_clock [get_clocks clk]
}
set check_ps [expr {[info exists ::env(CHECK_PS)] && $::env(CHECK_PS) ne "" ? $::env(CHECK_PS) : 1000}]
constrain $check_ps 0
if { [file exists $r.spef] } {
  read_spef $r.spef                 ;# ASAP7: extracted from the routed wires
} else {                            ;# GT2N, GT3: no extraction rules, estimate
  source [expr {$node eq "gt3" ? "/proj/flow/platforms/gt3" : $plat}]/setRC.tcl
  estimate_parasitics
}
say check_ps $check_ps
with_output_to_variable tree { report_clock_latency -include_internal_latency -clocks clk }
set latency 0
if {[regexp {([\d.]+)\s+([\d.]+) latency} $tree -> a b]} {
  set latency [format %.1f [expr {($a + $b) / 2}]]; say tree_min_ps $a; say tree_max_ps $b
}
constrain $check_ps $latency

# slack by kind of path: clk is ours, io the neighbours'. in: 0.8 of the period is ours, thru: 0.6
proc slack {delay from to} {
  set p [lindex [find_timing_paths -path_delay $delay -from [get_clocks $from] -to [get_clocks $to]] 0]
  return [expr {$p eq "" ? "" : [format %.1f [get_property $p slack]]}]
}
say setup_wns_ps [format %.1f [worst_slack -max]]
say hold_wns_ps  [format %.1f [worst_slack -min]]
set slowest 0
foreach {name from to share} {reg clk clk 1 in io clk 0.8 out clk io 0.8 thru io io 0.6} {
  set s [slack max $from $to]; if {$s eq ""} { continue }
  say setup_${name}_ps $s
  set slowest [expr {max($slowest, $check_ps - $s / $share)}]
  if {$name eq "reg"} { say hold_reg_wns_ps [slack min $from $to] } else { say hold_${name}_ps [slack min $from $to] }
}
with_output_to_variable t { report_clock_min_period -clocks clk }
if {[regexp {period_min = ([\d.]+) fmax = ([\d.]+)} $t -> a b]} {
  say fmax_mhz [format %.0f $b]                                        ;# between our own registers
  say fmax_pins_mhz [format %.0f [expr {1e6 / max($slowest, $a)}]]     ;# and with a fifth of the period for the neighbour at each pin
}
say slew_violations [sta::max_slew_violation_count]
say cap_violations [sta::max_capacitance_violation_count]
say fanout_violations [sta::max_fanout_violation_count]
if {[sta::max_slew_violation_count]} { say slew_worst_percent [format %.0f [expr {100 * [sta::max_slew_check_slack_limit]}]] }
if {[sta::max_capacitance_violation_count]} { say cap_worst_percent [format %.0f [expr {100 * [sta::max_capacitance_check_slack_limit]}]] }
say registers [llength [all_registers -clock_pins]]
say macros [llength [get_cells -quiet -hierarchical * -filter is_macro==1]]
puts "CHECK SETUP"; check_setup -verbose
puts $tree
puts "WORST SETUP"
report_checks -path_delay max -format full_clock_expanded -fields {slew cap fanout} -digits 1
puts "WORST HOLD"
report_checks -path_delay min -format full_clock_expanded -fields {slew cap fanout} -digits 1
puts "WORST SLEWS AND LOADS"
report_check_types -max_slew -max_capacitance -max_fanout -digits 1
if {[file isdirectory /work/views]} {                ;# model of the block for the level above, at this corner
  set_clock_latency -source 0 [all_clocks]
  write_timing_model -library_name ${block}_$corner /work/views/${block}_$corner.lib
}

# Busy: new random data on every bus each cycle. Idle: only the clock moves. Glitches are not included, neither is the
# inside of our macros (their own sign-off has it).
set_power_activity -input -activity 0.5 -duty 0.5
foreach {p a d} {rst_n 0 1 cfg_burst 0 1 lane_id 0 0 int4_i 0 1 tok_i 0 0.5 v_i 0 1 first_i 0.03 0.016 last_i 0.03 0.016
                 cmd_valid 0 0 r_valid 0.375 0.75 w_ready 0.375 0.75 ar_ready 0 1} {
  if { [llength [get_ports -quiet $p*]] } { set_power_activity -input_ports [get_ports $p*] -activity $a -duty $d }
}
puts "POWER busy"
report_power -digits 4
set_power_activity -input -activity 0 -duty 0
foreach {p d} {rst_n 1 v_i 0 r_valid 0 cmd_valid 0 w_ready 0} {
  if { [llength [get_ports -quiet $p]] } { set_power_activity -input_ports [get_ports $p] -activity 0 -duty $d }
}
puts "POWER idle"
report_power -digits 4
