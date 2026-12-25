# write_timing_model stops at a pin that is none: waits for a debugger, then calls it
set b $::env(BLOCK); set corner $::env(CORNER); set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_$corner.lib }
read_db /in/results/asap7/$b/base/4_1_cts.odb; source /flow/long_wires_rc.tcl; estimate_parasitics -placement
create_clock -name clk -period 1000 [get_ports lclk]; set_propagated_clock [get_clocks clk]; worst_slack -max
puts "WHY ready"; flush stdout; for {set i 0} {$i < 600 && ![file exists /out/go]} {incr i} { after 200 }
puts "WHY table: [catch {write_timing_model -library_name x /out/table.lib} m] $m"
exit
