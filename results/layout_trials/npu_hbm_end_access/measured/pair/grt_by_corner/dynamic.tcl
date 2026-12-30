# Global routing estimate only. No detailed wires or SPEF.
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
source /proj/flow/busy.tcl
foreach f [glob -nocomplain /rams/*_$corner.lib] { read_ram $f }
set base /work/results/$node/$block/base/6_final
read_db /tmp/input/5_1_grt.odb

proc say {k v} { puts "TRIAL_GRT $::env(NODE) $::env(BLOCK) $::env(CORNER) $k $v" }
# the constraints of the layout once more, with other values of CLK_PS and IO_LATENCY; the tree is real now. They are read at global level and may set any
# name there (one block's file set "r" and would have lost the extracted wires without a word), so the names of this script are put back behind them
proc constrain {ps latency} {
  foreach n {node block corner plat base check_ps latency tree rule} { if {[info exists ::$n]} { set mine($n) [set ::$n] } }
  set ::env(DESIGN_NAME) $::env(BLOCK); set ::env(CLK_PS) $ps; set ::env(IO_LATENCY) $latency
  uplevel #0 source /proj/flow/constraint.sdc
  foreach {n v} [array get mine] { set ::$n $v }
  foreach c [all_clocks] { if {[llength [get_property $c sources]]} { set_propagated_clock $c } }      ;# clk, and what leaves with it (clk_o of hbf_die_pins: ideal, it was 200 ps wrong)
  # What drives our pins is a real buffer: 40 ps edges, at the clock too. Measured on hbf_wr_dir: with a clock edge of 0 / 40 / 100 / 300 ps the
  # whole macro runs 0 / 10 / 22 / 46 ps later, and a model made with an ideal edge hides that from the level above.
  set_input_transition 40 [all_inputs]
}
set check_ps [expr {[info exists ::env(CHECK_PS)] && $::env(CHECK_PS) ne "" ? $::env(CHECK_PS) : 1000}]
constrain $check_ps 0
source $plat/setRC.tcl
estimate_parasitics -global_routing
say check_ps $check_ps
with_output_to_variable tree { report_clock_latency -include_internal_latency -clocks clk }
set latency 0
if {[regexp {([\d.]+)\s+([\d.]+) latency} $tree -> a b]} {
  set latency [format %.1f [expr {($a + $b) / 2}]]; say tree_min_ps $a; say tree_max_ps $b
}
constrain $check_ps $latency

# slack by kind of path: clk is ours, io the neighbours'. in: 0.8 of the period is ours, thru: 0.6
# (one path comes for every group, resets and clock gates have groups of their own: the smallest slack of all counts)
proc slack {delay from to} {
  set worst ""
  # All 1:1 clocks forwarded through the tile are synchronous with clk.
  # Include paths that cross columns as well as head-to-group paths.
  if {$::block eq "attn_tile"} {
    set internal {clk head col_* grp_*}
    if {$from eq "clk"} { set from $internal }
    if {$to eq "clk"} { set to $internal }
  }
  foreach p [find_timing_paths -path_delay $delay -from [get_clocks $from] -to [get_clocks $to]] {
    set s [get_property $p slack]; if {$worst eq "" || $s < $worst} { set worst $s }
  }
  return [expr {$worst eq "" ? "" : [format %.1f $worst]}]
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
puts "TRIAL_LATENCY $latency"
foreach t {max min} {
  report_worst_slack -$t -digits 4
  report_tns -$t -digits 4
  report_checks -path_delay $t -sort_by_slack -group_path_count 1 -digits 4
}
puts "COMPLETE_DYNAMIC $corner"
