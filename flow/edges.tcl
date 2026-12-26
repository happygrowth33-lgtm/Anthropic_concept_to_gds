# Edges at the output pins of a block with the wire of its neighbour behind them: LOADF fF (default 30), set BEFORE the wires are read, and these are read once.
# No report of the flow shows them: repair_design looks at the pins of cells only, and signoff.tcl sets its 30 fF after the wires have been read, where a load counts at the
# driver only (hbf_blk: 371 ps shown, 828 right). The library ends at 320 ps. Writes nothing.
#   BLOCK, CLK_PS, CORNER (TT), MACROS as for signoff.tcl
#   DB=4_1_cts.odb   a layout that waits for its routing: wires estimated from the placement; without DB the finished one with its extracted wires
#   REPAIR=1         then flow/host_ports.tcl (a strong cell beside every output pin) on this database, and the same figures again
# docker run --rm -v <clone>/flow:/proj/flow:ro -v <results of the run>:/work/results:ro -w /tmp -e BLOCK=... -e CLK_PS=... -e DB=4_1_cts.odb -e REPAIR=1 <image> openroad -exit /proj/flow/edges.tcl
set block $::env(BLOCK); set corner [expr {[info exists ::env(CORNER)] ? $::env(CORNER) : "TT"}]; set load [expr {[info exists ::env(LOADF)] ? $::env(LOADF) : 30}]
set plat /OpenROAD-flow-scripts/flow/platforms/asap7; set lib $plat/lib/NLDM/asap7sc7p5t; set dir /work/results/asap7/$block/base
foreach f [list {*}[glob ${lib}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${lib}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${lib}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach f [glob -nocomplain /rams/*_$corner.lib /macros/*/views/*_$corner.lib] { read_liberty $f }
set db [expr {[info exists ::env(DB)] && $::env(DB) ne "" ? $::env(DB) : ""}]; read_db $dir/[expr {$db eq "" ? "6_final.odb" : $db}]
set ::env(DESIGN_NAME) $block; if {![info exists ::env(IO_LATENCY)]} { set ::env(IO_LATENCY) 0 }
source /proj/flow/constraint.sdc; foreach c [all_clocks] { if {[llength [get_property $c sources]]} { set_propagated_clock $c } }; set_input_transition 40 [all_inputs]
source /proj/flow/busy.tcl; source $plat/setRC.tcl
proc edges {what first} {
  if {$::load ne "own"} { set_load $::load [all_outputs] }                          ;# own: the loads of the block's own .sdc
  if {$::db eq ""} { if {$first} { wires $::dir/6_final } } else { estimate_parasitics -placement }
  set l {}; set dark 0; set worst 0; set who "-"
  foreach p [all_outputs] {
    set s 0; foreach e {slew_max_rise slew_max_fall} { set v [get_property $p $e]; if {[string is double -strict $v] && $v > $s} { set s $v } }
    if {$s <= 0} { incr dark; continue }                                            ;# constants, and pins behind a macro without a timing model
    lappend l $s; if {$s > $worst} { set worst $s; set who [get_full_name $p] }
  }
  set l [lsort -real $l]; set n [llength $l]; if {!$n} { puts "EDGES $::block $what outputs 0 without_edge $dark"; return }
  puts "EDGES $::block $what outputs $n without_edge $dark over_100 [llength [lmap x $l { if {$x <= 100} { continue }; set x }]] over_320 [llength [lmap x $l { if {$x <= 320} { continue }; set x }]] median [format %.0f [lindex $l [expr {$n / 2}]]] worst [format %.0f $worst] at $who setup_wns [format %.1f [worst_slack -max]] hold_wns [format %.1f [worst_slack -min]] cells [llength [[ord::get_db_block] getInsts]]"
}
edges [expr {$db eq "" ? "routed" : "estimated"}] 1
if {[info exists ::env(REPAIR)] && $::env(REPAIR) eq "1" && $db ne ""} {
  if {![info exists ::env(CELL_PAD_IN_SITES_DETAIL_PLACEMENT)]} { set ::env(CELL_PAD_IN_SITES_DETAIL_PLACEMENT) 0 }
  source /proj/flow/host_ports.tcl; edges repaired 0
}
