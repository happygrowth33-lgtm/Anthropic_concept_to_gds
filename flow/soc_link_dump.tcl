# Netlist and wires of a routed soc_trial for soc_link_pair.py. Called by soc_link_sta.sh.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
read_db $::env(ODB)
define_process_corner -ext_model_index 0 X
extract_parasitics -ext_model_file $plat/rcx_patterns.rules
write_spef /out/tile.spef
set block [ord::get_db_block]
set f [open /out/tile.net w]
foreach n [$block getNets] {
  if {[$n getSigType] in {POWER GROUND}} { continue }
  set pins {}
  foreach t [$n getBTerms] { lappend pins "port [string map {\\ {}} [$t getName]] [$t getIoType]" }
  foreach t [$n getITerms] { lappend pins "[string map {\\ {}} [[$t getInst] getName]] [[$t getMTerm] getName] [$t getIoType]" }
  puts $f "net [string map {\\ {}} [$n getName]] [llength $pins]"
  foreach p $pins { puts $f "  $p" }
}
foreach i [$block getInsts] { puts $f "inst [string map {\\ {}} [$i getName]] [[$i getMaster] getName] [$i isPlaced]" }
close $f
puts "nets [llength [$block getNets]], cells [llength [$block getInsts]]"
