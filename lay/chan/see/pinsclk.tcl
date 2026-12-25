# The clock for the core dies: cells between hbf_dat and the ports, arrival at both ports against the tick of hbf_dat
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach d [glob /models/*] { set b [file tail $d]; read_liberty $d/results/asap7/$b/base/${b}_typ.lib }
read_db /in/results/asap7/hbf_base_die_ch/base/4_1_cts.odb
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
create_clock -name clk -period 1000 [get_ports lclk]; set_propagated_clock [all_clocks]; estimate_parasitics -placement
set block [ord::get_db_block]
foreach p {{pins_clk[0]} {pins_clk[1]}} {
  set bt [$block findBTerm $p]; set net [$bt getNet]; set way {}
  while {1} {
    set d [$net getFirstOutput]; set i [$d getInst]; set b [$i getBBox]; lappend way [format "%s %s (%.0f %.0f)" [[$i getMaster] getName] [$i getName] [expr {[$b xMin]/1000.0}] [expr {[$b yMin]/1000.0}]]
    if {[$i isBlock]} { break }
    foreach t [$i getITerms] { if {[$t isInputSignal]} { set net [$t getNet] } }
  }
  set b [$bt getBBox]; puts [format "%s at %.0f %.0f: %s" $p [expr {[$b xMin]/1000.0}] [expr {[$b yMin]/1000.0}] [join $way { <- }]]
}
foreach pin {u_channel.u_dat/ck_th_i u_channel.u_dat/clk {u_channel.u_dat/ck_th_o[0]} {u_channel.u_dat/ck_th_o[1]} {pins_clk[0]} {pins_clk[1]}} { puts "== $pin"; report_arrivals $pin }
exit
