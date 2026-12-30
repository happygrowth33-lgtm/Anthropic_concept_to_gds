# Load the exact TT binary Liberty set from the 8-bit source run.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
source $plat/liberty_suppressions.tcl
set libs [lsort [glob /tmp/libs/*.blib]]
if {[llength $libs] != 6} {error "expected 5 RVT TT libraries and the PE group"}
foreach p $libs {read_liberty $p}
read_db $source_db
read_sdc $constraints
source $plat/setRC.tcl
set b [ord::get_db_block]
puts "TT_LOADED [$b getName] [llength [$b getBTerms]] [llength [all_clocks]]"
set_routing_layers -signal M2-M7 -clock M2-M7
if {[info exists guide_path]} {read_guides $guide_path}
estimate_parasitics $rc_mode
puts "PARASITICS $rc_mode"
foreach which {max min} {
    report_worst_slack -$which -digits 4
    report_tns -$which -digits 4
    report_checks -path_delay $which -group_path_count 3 -digits 4 -fields {cap slew input_pins nets} > /work/$which.rpt
}
report_clock_min_period
puts "TT_DONE"
