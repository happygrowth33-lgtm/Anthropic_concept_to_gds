# which cells drive the output pins, how far away they stand and what edge they give with the load of LOAD fF
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach f [glob -nocomplain /rams/*_TT.lib] { read_liberty $f }
read_db $::env(ODB); read_sdc $::env(SDC); set_propagated_clock [get_clocks clk]
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl; set_load $::env(LOAD) [all_outputs]; estimate_parasitics -placement
set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]
foreach port [$block getBTerms] {
  if {[$port getIoType] ne "OUTPUT" || [set net [$port getNet]] eq "NULL" || [set from [$net getFirstOutput]] eq "NULL"} continue
  set b [[lindex [$port getBPins] 0] getBBox]; set d [$from getBBox]
  set far [expr {(abs(([$d xMin]+[$d xMax])/2-([$b xMin]+[$b xMax])/2)+abs(([$d yMin]+[$d yMax])/2-([$b yMin]+[$b yMax])/2))/double($u)}]
  set p [get_ports [$port getName]]; set s [expr {max([get_property $p slew_max_rise],[get_property $p slew_max_fall])}]
  set m [[[$from getInst] getMaster] getName]; set bus [regsub {\[.*} [$port getName] ""]; set more [expr {[$net getITermCount] - 1}]
  puts "D $bus $m [format %.1f $far] [format %.0f $s] $more"
}
