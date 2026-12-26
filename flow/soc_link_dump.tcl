# Netlist and wires of a routed soc_trial for soc_link_pair.py. Called by soc_link_sta.sh. WIRES=grt: wires from the global routes instead of the extraction.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
read_db $::env(ODB)
if {[info exists ::env(WIRES)] && $::env(WIRES) eq "grt"} {
  # not routed in detail yet: every wire with the layers of its global route
  read_liberty $plat/lib/NLDM/asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.lib.gz
  source $plat/setRC.tcl
  read_guides $::env(GUIDES)
  estimate_parasitics -global_routing -spef_file /out/tile.spef
} else {
  define_process_corner -ext_model_index 0 X
  extract_parasitics -ext_model_file $plat/rcx_patterns.rules
  write_spef /out/tile.spef
}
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
