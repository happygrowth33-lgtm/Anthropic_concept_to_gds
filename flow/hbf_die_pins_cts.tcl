# PRE_CTS_TCL of hbf_die_pins: the clock line between the edges stays as hbf_die_pins_place.tcl has put it. Trees are built only behind
# its two branches, cu for the registers at the upper edge and cd for those at the lower one, and behind every clock gate that hangs on
# them: with nets given by name the tool does not go on behind a gate by itself (1,152 registers then hung on one ICGx1, hold -16.7 ns).
set nets {}
foreach name {cu cd} {
  set net [[ord::get_db_block] findNet $name]; lappend nets $name
  foreach t [$net getITerms] {
    set i [$t getInst]
    if {[string match ICG* [[$i getMaster] getName]]} { lappend nets [[[$i findITerm GCLK] getNet] getName] }
  }
}
set ::env(CTS_ARGS) [list -sink_clustering_enable -clk_nets $nets]
puts "clock trees behind the line: [lmap n $nets { list $n [expr {[llength [[[ord::get_db_block] findNet $n] getITerms]] - 1}] }]"
# delay cells HB1..4xp67 for the hold repair of this step: one HB4 does what four BUFx2 do. cts.tcl forbids cells after this file
set ::env(DONT_USE_CELLS) [string map {"*xp*" {[A-GI-Z]*xp*}} $::env(DONT_USE_CELLS)]
puts "not allowed: $::env(DONT_USE_CELLS)"
