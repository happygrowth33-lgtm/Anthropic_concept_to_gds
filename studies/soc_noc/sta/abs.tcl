# Timing models of the two ends of a source-synchronous link, as a parent would see them
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
set libs [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib]
foreach f $libs { read_liberty $f }
set b $::env(B)
read_db /syn/out/${b}_asap7_1000_W128/results/asap7/$b/base/1_synth.odb
create_clock -name clk -period 1000 [get_ports clk]
if {[llength [get_ports -quiet clk_i]]} { create_clock -name fwd -period 1000 [get_ports clk_i]; set_clock_groups -asynchronous -group clk -group fwd }
set_propagated_clock [all_clocks]
write_timing_model -library_name $b -cell_name $b /w/out/$b.lib
puts "WROTE $b"
exit
