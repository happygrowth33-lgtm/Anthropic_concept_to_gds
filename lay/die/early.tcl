# Model and outline of a macro of the die after its clock tree, wires estimated: for a first look at the timing between the parts (early.sh)
set c $::env(CORNER); set block $::env(BLOCK); set plat /OpenROAD-flow-scripts/flow/platforms/asap7; set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${c}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${c}_nldm_220122.lib.gz ${l}_SEQ_RVT_${c}_nldm_220123.lib] { read_liberty $f }
read_db /work/results/asap7/$block/base/4_1_cts.odb
set ::env(DESIGN_NAME) $block; source /proj/flow/constraint.sdc
foreach k [all_clocks] { if {[llength [get_property $k sources]]} { set_propagated_clock $k } }
set_input_transition 40 [all_inputs]
source $plat/setRC.tcl; estimate_parasitics -placement
puts "EARLY $block $c set-up [format %.1f [worst_slack -max]] hold [format %.1f [worst_slack -min]]"
if {[info exists ::env(PATHS)]} {                                   ;# worst paths instead of models
  foreach d {max min} { puts "== $d"; report_checks -path_delay $d -group_path_count 12 -format end -digits 1 }
  puts "== hold between registers"; report_checks -path_delay min -from [all_registers -clock_pins] -to [all_registers -data_pins] -group_path_count 4 -format end -digits 1
  puts "== hold from the inputs"; report_checks -path_delay min -from [all_inputs -no_clocks] -group_path_count 4 -format end -digits 1
  foreach d {max min} { report_checks -path_delay $d -format full_clock_expanded -fields {slew cap net fanout} -digits 1 }
  foreach p $::env(PATHS) { if {$p ne "1"} { foreach d {max min} { report_checks -path_delay $d -to $p -format full_clock_expanded -fields {slew cap net fanout} -digits 1 } } }
  report_check_types -max_slew -digits 0
  exit
}
write_timing_model -library_name ${block}_$c /out/$::env(NAME)_$c.lib
if {$c eq "TT"} { write_abstract_lef /out/$::env(NAME).lef }
