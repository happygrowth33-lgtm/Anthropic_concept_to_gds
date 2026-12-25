# Delay of the clock tree of a run from a database after the clock tree (estimated wires) or from the finished one (SPEF=...): least, 10 %,
# median, 90 % and most over all registers, clock gates and memories. The median of the registers is what IO_LATENCY has to be.
# docker: ODB SDC [SPEF] [CLOCK] in the environment; tree.sh <run> does it
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach f [glob -nocomplain /rams/*_TT.lib] { read_liberty $f }
read_db $::env(ODB); read_sdc $::env(SDC)
set c [expr {[info exists ::env(CLOCK)] ? $::env(CLOCK) : "clk"}]
set_propagated_clock [get_clocks $c]
if {[info exists ::env(SPEF)]} { read_spef $::env(SPEF) } else { source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl; estimate_parasitics -placement }
foreach p [all_registers -clock_pins] {
  set n [get_full_name $p]
  if {[catch {get_property $p arrival_max_rise} hi]} { continue }
  set m [get_property [get_cells -of_objects $p] ref_name]
  set kind [expr {[string match ram2p* $m] ? "memories" : [string match ICG* $m] ? "gates" : "registers"}]
  lappend at($kind) [list $hi $n]
}
foreach k [array names at] {
  set v [lsort -real -index 0 $at($k)]; set n [llength $v]
  puts "TREE $k $n: [join [lmap q {0 0.1 0.5 0.9 1} { format %.0f [lindex [lindex $v [expr {int($q * ($n - 1))}]] 0] }] { / }] ps   first [lindex [lindex $v 0] 1]   last [lindex [lindex $v end] 1]"
}
report_clock_skew -clocks $c
