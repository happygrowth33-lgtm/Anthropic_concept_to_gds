# Output pins of my macros: a strong cell beside every pin. The flow buffers each output with a BUFx3 and the placement puts it where it likes, up to 160 um from the pin;
# with 30 fF at the pins 2,201 of 4,476 outputs of ucie_adapter_wrap had edges over 100 ps, the worst 499 ps (hbf_route 2,249 of 4,943, hbf_mgt 117 of 331), and nothing
# in the flow repairs that: repair_design looks at cells, not at ports. Here the weak drivers become BUFx8 and a pin whose driver stands farther than 20 um away gets a
# BUFx8 of its own. Before the global routing (PRE_GLOBAL_ROUTE_TCL), so that its repair_design puts repeaters into the ways to the new cells.
source /proj/flow/port_buffers.tcl
set hp_block [ord::get_db_block]; set hp_strong [[ord::get_db] findMaster BUFx8_ASAP7_75t_R]; set hp_n 0
foreach hp_port [$hp_block getBTerms] {
  if {[$hp_port getIoType] ne "OUTPUT" || [set hp_net [$hp_port getNet]] eq "NULL" || [set hp_from [$hp_net getFirstOutput]] eq "NULL"} { continue }
  if {[regexp {^BUFx[2345]_} [[[$hp_from getInst] getMaster] getName]]} { [$hp_from getInst] swapMaster $hp_strong; incr hp_n }
}
puts "host_ports: $hp_n weak drivers of output pins made BUFx8"
port_buffers 20
set_placement_padding -global -left $::env(CELL_PAD_IN_SITES_DETAIL_PLACEMENT) -right $::env(CELL_PAD_IN_SITES_DETAIL_PLACEMENT)
detailed_placement; check_placement -verbose
