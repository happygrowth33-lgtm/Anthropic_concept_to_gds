# Checks on a routed block: timing at one corner, power busy and idle.
# Called by signoff.sh with NODE, BLOCK, CORNER and CLK_PS set.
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
foreach pat [list "/macro/results/$node/*/base/*_typ.lib" "/macros/*/results/$node/*/base/*_typ.lib" "/rams/*_TT.lib"] {
  foreach f [glob -nocomplain $pat] { read_liberty $f }
}
set r /work/results/$node/$block/base/6_final
read_db $r.odb
read_sdc $r.sdc
set clk_uncert_setup [expr {[info exists ::env(CLK_UNCERT_SETUP)] && $::env(CLK_UNCERT_SETUP) ne "" ? $::env(CLK_UNCERT_SETUP) : 40}]
set clk_uncert_hold  [expr {[info exists ::env(CLK_UNCERT_HOLD)]  && $::env(CLK_UNCERT_HOLD)  ne "" ? $::env(CLK_UNCERT_HOLD)  : 20}]
set ocv_early        [expr {[info exists ::env(OCV_EARLY)]        && $::env(OCV_EARLY)        ne "" ? $::env(OCV_EARLY)        : 0.95}]
set ocv_late         [expr {[info exists ::env(OCV_LATE)]         && $::env(OCV_LATE)         ne "" ? $::env(OCV_LATE)         : 1.05}]
set_clock_uncertainty -setup $clk_uncert_setup [all_clocks]
set_clock_uncertainty -hold  $clk_uncert_hold  [all_clocks]
set_timing_derate -early $ocv_early
set_timing_derate -late  $ocv_late
if { [file exists $r.spef] } {
  read_spef $r.spef                 ;# ASAP7: extracted from the routed wires
} else {                            ;# GT2N, GT3: no extraction rules, estimate
  source [expr {$node eq "gt3" ? "/proj/flow/platforms/gt3" : $plat}]/setRC.tcl
  estimate_parasitics
}
proc say {k v} { puts "SIGNOFF $::env(NODE) $::env(BLOCK) $::env(CORNER) $k $v" }
say setup_wns_ps [format %.1f [expr {[worst_slack -max]}]]
say hold_wns_ps [format %.1f [expr {[worst_slack -min]}]]
# The block's pins are timed against a clock without delay. A register behind a pin then looks as if its clock came
# too late by the whole depth of the tree, although the neighbour's clock is as late. So also: register to register.
set reg_paths [find_timing_paths -path_delay min -from [all_registers -clock_pins]]
if { [llength $reg_paths] > 0 } {
  say hold_reg_wns_ps [format %.1f [get_property [lindex $reg_paths 0] slack]]
} else {
  say hold_reg_wns_ps NA
}
report_clock_min_period -include_port_paths

# Busy: new random data on every bus each cycle. Idle: only the clock moves.
# Glitches are not included.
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
