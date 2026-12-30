set plat /OpenROAD-flow-scripts/flow/platforms/asap7
source $plat/liberty_suppressions.tcl
set libs [lsort [glob /tmp/libs/*.blib]]
if {[llength $libs]!=24} {error "unexpected library count"}
foreach lib $libs {read_liberty $lib}
read_db /tmp/test.odb
read_sdc /tmp/clock.sdc
source $plat/setRC.tcl
set_propagated_clock [all_clocks]
if {abs([get_property [get_clocks clk] period]-1000)>0.01} {error "clock mismatch"}
read_spef /work/measured.spef
report_parasitic_annotation
set pin [get_pins -quiet _091332_/Y]
if {[llength $pin]!=1} {error "missing output"}
puts "TIMING_TT_START"
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
report_tns -digits 4
puts "THROUGH_DATA_START"
report_checks -through $pin -path_delay max -format full_clock_expanded -fields {nets capacitance slew} -digits 4
report_checks -through $pin -path_delay min -format full_clock_expanded -fields {nets capacitance slew} -digits 4
puts "THROUGH_DATA_END"
report_checks -path_delay max -format full_clock_expanded -digits 4
report_checks -path_delay min -format full_clock_expanded -digits 4
puts "TIMING_TT_END"
