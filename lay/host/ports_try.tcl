set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach f [glob -nocomplain /rams/*_TT.lib] { read_liberty $f }
read_db $::env(ODB); read_sdc $::env(SDC); set_propagated_clock [get_clocks clk]
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
source /proj/flow/port_buffers.tcl
proc look {what} { set_load 30 [all_outputs]; estimate_parasitics -placement; puts "TRY $what"; port_edges
  foreach {g how} {pins {-to [all_outputs]} inputs {-from [all_inputs -no_clocks]} registers {-from [all_registers -clock_pins] -to [all_registers -data_pins]}} {
    foreach m {max min} { set p [eval find_timing_paths -path_delay $m $how]; if {[llength $p]} { puts "TRY   $g $m [format %.1f [get_property [lindex $p 0] slack]] [get_full_name [get_property [lindex $p 0] endpoint]]" } } } }
look before
set t0 [clock seconds]; source /proj/flow/host_ports.tcl; puts "TRY [expr {[clock seconds]-$t0}] s for the hook"
look after
set f [open /proc/self/status]; puts "TRY peak [lsearch -inline [split [read $f] \n] VmHWM*]"
