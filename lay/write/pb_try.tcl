# Trial of hbf_wr_cores_pre_grt.tcl on the clock tree step of a run. PART=place: the hook and the legaliser, writes pb_try.odb; PART=time: edges at the output pins and
# slacks of STAGE with estimated wires (two parts because one session needs more than 1 GB for hbf_dat)
source $::env(SCRIPTS_DIR)/load.tcl
source /ports/port_buffers.tcl
if {$::env(PART) eq "place"} {
  load_stage_input 4_1_cts.odb
  set f [open /ports/hbf_wr_cores_pre_grt.tcl]; set t [read $f]; close $f; eval $t
  check_placement -verbose; write_db $::env(RESULTS_DIR)/pb_try.odb; file copy -force $::env(RESULTS_DIR)/4_1_cts.sdc $::env(RESULTS_DIR)/pb_try.sdc; exit
}
load_stage_input $::env(STAGE)
source $::env(PLATFORM_DIR)/setRC.tcl; set_propagated_clock [all_clocks]; estimate_parasitics -placement
foreach l {5 30} { set_load $l [all_outputs]; puts "RESULT $::env(STAGE), $l fF at the outputs"; port_edges 100; port_edges 160; port_edges 320 }
set_load 5 [all_outputs]; with_output_to_variable t { report_check_types -max_slew -violators -digits 1 }
puts "RESULT set-up [format %.1f [worst_slack -max]], hold [format %.1f [worst_slack -min]], [regexp -all -line {\(VIOLATED\)} $t] slews over the limit"
exit
