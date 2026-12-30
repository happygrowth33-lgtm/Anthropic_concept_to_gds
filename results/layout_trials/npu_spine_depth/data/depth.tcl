suppress_message STA 1212
suppress_message STA 1173
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] {read_liberty $f}
foreach f [glob -nocomplain /rams/*_TT.lib] {read_liberty $f}
foreach f [glob -nocomplain /macros/*/views/*_TT.lib] {puts "CHILD $f";read_liberty $f}
set base /work/results/asap7/$::env(BLOCK)/base/4_cts
read_db $base.odb
read_sdc $base.sdc
set_propagated_clock [get_clocks clk]
set_input_transition 40 [all_inputs]
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
estimate_parasitics -placement
puts "DEPTH $::env(BLOCK)"
report_clock_latency -include_internal_latency -clocks clk
puts "EXTERNAL"
report_clock_latency -clocks clk
puts "DONE $::env(BLOCK)"
