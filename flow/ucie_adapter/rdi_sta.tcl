# timing of the RDI side of the finished synthesis netlist when the wires of the band between PHY and adapter take their share:
# r_pl_* arrive IN ps after the clock edge, r_lp_* have to be there OUT ps before the next one; no wires inside
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
set r /work/results/asap7/ucie_adapter/base/1_synth
read_db $r.odb
read_sdc $r.sdc
set in [get_ports r_pl_*]
set out [get_ports r_lp_*]
set_input_delay $::env(IN) -clock clk $in
set_output_delay $::env(OUT) -clock clk $out
puts "== worst path from every group of inputs"
foreach p {r_pl_trdy r_pl_valid r_pl_error r_pl_data* r_pl_state_sts* r_pl_stallreq r_pl_trainerror r_pl_inband_pres r_pl_wake_ack r_pl_clk_req r_pl_cfg_vld r_pl_cfg_crd r_pl_cfg[*] r_pl_speedmode* r_pl_lnk_cfg*} {
  set g [get_ports -quiet $p]
  if {[llength $g] == 0} { puts "$p: no such port"; continue }
  puts "-- $p"
  report_checks -path_delay max -from $g -format end -digits 1
}
puts "== worst path to every group of outputs"
foreach p {r_lp_data* r_lp_valid r_lp_irdy r_lp_state_req* r_lp_stallack r_lp_linkerror r_lp_wake_req r_lp_clk_ack r_lp_cfg_vld r_lp_cfg[*] r_lp_cfg_crd} {
  set g [get_ports -quiet $p]
  if {[llength $g] == 0} { puts "$p: no such port"; continue }
  puts "-- $p"
  report_checks -path_delay max -to $g -format end -digits 1
}
puts "== the worst path from r_pl_* in full"
report_checks -path_delay max -from $in -format full -fields {fanout cap slew} -digits 1
puts "== the worst path to r_lp_* in full"
report_checks -path_delay max -to $out -format full -fields {fanout cap slew} -digits 1
