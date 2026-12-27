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
read_db $base.odb

proc say {k v} { puts "SIGNOFF $::env(NODE) $::env(BLOCK) $::env(CORNER) $k $v" }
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
if { $node eq "asap7" || [file exists $base.spef] } {
  wires $base                       ;# ASAP7: extracted from the routed wires, never estimated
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
# Pins over the limit of slew or load. Pins on constants do not count: one tie cell drives up to 71 of them, and nothing
# ever switches there. slew_worst_percent: -20 means 20 % longer than allowed.
proc over_limit {kind key} {
  with_output_to_variable t "report_check_types -max_$kind -violators -digits 1"
  set n 0; set still 0; set lost 0; set worst 0; set where ""
  foreach line [split $t \n] {
    if {![regexp {^(\S+)\s+([\d.]+)\s+([\d.]+)\s+(-[\d.]+) \(VIOLATED\)} $line -> pin limit value slack]} { continue }
    set p [get_pins -quiet $pin]; if {$p eq ""} { set p [get_ports -quiet $pin] }
    if {$p eq ""} { incr lost } elseif {[sta::pin_sim_logic_value [lindex $p 0]] in {0 1}} { incr still; continue }
    incr n; set percent [expr {100.0 * $slack / $limit}]; if {$percent < $worst} { set worst $percent; set where $pin }
  }
  say ${key}_violations $n
  if {$n} { say ${key}_worst_percent [format %.0f $worst]; puts "WORST $kind $where, $lost pins not found by name" }
  if {$still} { say ${key}_on_constants $still }
}
over_limit slew slew
over_limit capacitance cap
say fanout_violations [sta::max_fanout_violation_count]
# The timing models of our macros hold for a clock edge of 40 ps, up to 100 ps they are right within 11 ps. How steep is it really?
set steep 0
foreach inst [[ord::get_db_block] getInsts] {
  if {![[$inst getMaster] isBlock]} { continue }
  foreach it [$inst getITerms] {
    if {[[$it getMTerm] getIoType] ne "INPUT" || ![regexp -nocase {^\w*cl?k\w*$} [[$it getMTerm] getName]]} { continue }
    set s [get_property [get_pins "[$inst getName]/[[$it getMTerm] getName]"] slew_max]
    if {$s > $steep} { set steep $s; set where [$inst getName] }
  }
}
if {$steep} { say clock_slew_at_macros_ps [format %.0f $steep]; puts "WORST clock slew $where" }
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
  foreach c [all_clocks] { if {![get_property $c is_generated]} { set_clock_latency -source 0 $c } }      ;# a clock made from ours keeps its way through the block
  # ck_h is the capture clock for the trunk's own output budget. Leaving it
  # defined during export makes its Liberty arc point back to ck_h itself.
  # Export the measured clk -> ck_h arc. The next constrain restores head.
  if {$block eq "attn_trunk"} { delete_generated_clock [get_clocks head] }
  write_timing_model -library_name ${block}_$corner /work/views/${block}_$corner.lib
}

# The rule for every block: a fifth of the period belongs to the neighbour at every pin. The block's own file can ask for more or for less, so
# this is measured by itself.
constrain $check_ps $latency
# Pins that go with a clock of their own (own_pins in the block's file) have no neighbour that ticks with us: there the block's budgets count
proc but_own {pins} { if {![info exists ::own_pins]} { return $pins }; foreach p $::own_pins { set own([get_full_name $p]) 1 }; return [lmap p $pins { if {[info exists own([get_full_name $p])]} { continue }; set p }] }
foreach {how pins} [list set_input_delay [but_own [all_inputs -no_clocks]] set_output_delay [but_own [all_outputs]]] { if {[llength $pins]} { $how [expr {0.2 * $check_ps}] -clock io $pins } }
set rule ""
foreach {from to} {io clk clk io io io} { set s [slack max $from $to]; if {$s ne "" && ($rule eq "" || $s < $rule)} { set rule $s } }
if {$rule ne ""} { say setup_pins_rule_ps $rule }

# Edges at our output pins with 30 fF behind them. repair_design looks at pins of cells only, so a pin of the block at the end of a long wire gets a slow edge
# without a message (hbf_rd_core: the worst 2,570 ps). A number for the level above, no criterion
constrain $check_ps $latency; set_load 30 [all_outputs]; set n 0; set worst 0; set where ""
foreach p [all_outputs] {
  set s 0; foreach e {slew_max_rise slew_max_fall} { set v [get_property $p $e]; if {[string is double -strict $v] && $v > $s} { set s $v } }
  if {$s > 100} { incr n }; if {$s > $worst} { set worst $s; set where [get_full_name $p] }
}
say out_edges_over_100_ps $n; say out_edge_worst_ps [format %.0f $worst]; if {$worst} { puts "WORST edge at an output $where" }

# The same paths once more, stricter: what a chip has on top of its corner. The kit has no data for it, these values are ASSUMED:
#   jitter of the clock: 25 ps for set-up (2.5 % of the period: generator about 10, noise of the supply along a tree of 200 to 500 ps about 15),
#     10 ps for hold (launch and capture are the same edge, only the noise between two branches is left)
#   differences on the chip: 5 % on every cell and wire, always the worse way: one gate of three fins varies by about 4.5 % (one sigma,
#     estimated), three sigma over ten gates in a row are 4.3 %. What both clock paths have in common counts once
#   load: 5 fF at every output, about 20 um of wire and a gate
# After the model for the level above, which adds its own.
constrain $check_ps $latency
set sta_crpr_enabled 1; set_timing_derate -early 0.95 -cell_delay -net_delay; set_timing_derate -late 1.05 -cell_delay -net_delay
set_clock_uncertainty -setup 25 [all_clocks]; set_clock_uncertainty -hold 10 [all_clocks]; set_load 5 [all_outputs]
say strict_setup_wns_ps [format %.1f [worst_slack -max]]; say strict_hold_wns_ps [format %.1f [worst_slack -min]]
set s [slack max clk clk]
if {$s ne ""} { say strict_setup_reg_ps $s; say strict_hold_reg_ps [slack min clk clk] }
with_output_to_variable t { report_clock_min_period -clocks clk }      ;# not 1 / (period - slack): that is wrong for paths of half a period
if {[regexp {period_min = ([\d.]+) fmax = ([\d.]+)} $t -> a b]} { say strict_fmax_mhz [format %.0f $b] }

# Power, see busy.tcl. The tables of the tool leave our hard macros out (their timing models know no power), the lines power_*_mw have them with
# what their own sign-off measured. power_full_memories_mw: busy, and every memory reads at every clock, an upper bound for what random data do not ask for.
foreach how {busy idle} {
  $how; puts "POWER $how"; report_power -digits 4; set in 0
  foreach {i m} [hard_macros] { set w [macro_mw $m $corner $how]; if {$w eq ""} { puts "WORST power: nothing known of $m" } else { set in [expr {$in + $w}] } }
  say power_${how}_mw [format %.3f [expr {[power_mw] + $in}]]; if {$in} { say power_${how}_in_macros_mw [format %.3f $in] }
  if {$how eq "busy" && [memories on]} { say power_full_memories_mw [format %.3f [expr {[power_mw] + $in}]]; memories off }
}
