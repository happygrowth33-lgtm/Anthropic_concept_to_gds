# Which constraint of the strip stops write_timing_model? The model once with a bare clock, then with one group of the constraints more each time.
set b $::env(BLOCK); set corner $::env(CORNER); set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_$corner.lib }
read_db /in/results/asap7/$b/base/4_1_cts.odb; source /flow/long_wires_rc.tcl; estimate_parasitics -placement
proc attempt {what} { set t [clock seconds]; set e [catch {write_timing_model -library_name x /out/$what.lib} msg]; puts "MODEL $what: [expr {$e ? "FAILS: $msg" : "ok"}] ([expr {[clock seconds] - $t}] s)"; flush stdout }
create_clock -name clk -period 1000 [get_ports lclk]; set_propagated_clock [get_clocks clk]; attempt bare
create_clock -name io -period 1000; set_input_delay 200 -clock io [get_ports r_pl_*]; set_output_delay 200 -clock io [get_ports r_lp_*]; attempt io
create_clock -name ref -period 10000 [get_ports refclk]; set_input_delay 5500 -clock ref [get_ports {aon_rst_n cold tj*}]; set_output_delay 5500 -clock ref [get_ports {run fatal quiet}]; attempt ref
source /flow/sync_rules.tcl; sync_rules clk ref; attempt sync
set_multicycle_path -setup 4 -to [get_pins u_channel.u_dat/rst_n]; set_multicycle_path -hold 3 -to [get_pins u_channel.u_dat/rst_n]; attempt multi
foreach c {0 1} { create_generated_clock -name pins$c -source [get_ports lclk] -divide_by 1 [get_ports "pins_clk\[$c\]"] }; attempt generated
exit
