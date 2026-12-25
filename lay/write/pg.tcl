# Does every power wire and every cell hang on the grid? On the newest stage of a run.
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
foreach n {VDD VSS} { if {[catch {check_power_grid -net $n} e]} { puts "RESULT $n $e" } else { puts "RESULT $n connected" } }
exit
