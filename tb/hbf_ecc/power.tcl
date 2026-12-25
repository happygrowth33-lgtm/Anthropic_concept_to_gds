# Power of the synthesised decoder (or encoder) for read traffic, at 1 GHz, typical corner.
# Run by tb/hbf_ecc/power.py. Register outputs get the toggle rates measured in RTL
# simulation (results/ecc_hold.json, per group of registers), inputs the rates of the traffic;
# OpenSTA spreads them through the logic. Glitches, wires and the clock tree are not included.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz \
             ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
set r /work/results/asap7/$::env(BLOCK)/base/1_synth
read_db $r.odb
read_sdc $r.sdc

# scenarios: name, words per cycle, input rate, then triples (group, cell name patterns of the
# group, bits of the group that change per cycle in simulation). Synthesis removes registers that never
# change, so the rate per register is taken over the registers the netlist still has.
proc scenario {name busy in_rate groups} {
  set_power_activity -input -activity $in_rate -duty 0.5
  foreach {p a d} [list rst_n 0 1 i_valid [expr {2 * $busy * (1 - $busy)}] $busy] {
    if { [llength [get_ports -quiet $p]] } { set_power_activity -input_ports [get_ports $p] -activity $a -duty $d }
  }
  foreach {g pats per_cycle} $groups {
    set cells {}
    foreach p $pats { lappend cells {*}[get_cells -quiet $p] }
    if { [llength $cells] } {
      set rate [expr {$per_cycle / [llength $cells]}]
      puts "GROUP $name $g registers [llength $cells] rate [format %.6f $rate]"
      set_power_activity -pins [get_pins -of_objects $cells -filter "direction == output"] -activity $rate -duty 0.5
    }
  }
  puts "POWER $name"
  report_power -digits 4
}
source /scen/scenarios.tcl
