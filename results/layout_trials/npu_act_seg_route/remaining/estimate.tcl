# For matched-model screening only. Recompute RC from placed coordinates for all
# nets even when an earlier detailed route exists. Never write signoff outputs.
source /tmp/diag/libraries.tcl
read_db /tmp/layout/input.odb
read_sdc /tmp/in/6_final.sdc
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
set db [ord::get_db_block]
if {[$db getName] ne "npu_act_seg"} {error "wrong top"}
set n 0
foreach inst [$db getInsts] {
    if {[regexp {^act_boost_[0-9]+$} [$inst getName]]} {incr n}
}
if {$n!=$::env(EXPECT)} {error "unexpected count $n"}
puts "MODEL placement TT cells=$n"
estimate_parasitics -placement
report_worst_slack -max -digits 2
report_worst_slack -min -digits 2
report_check_types -max_slew -max_capacitance -violators -digits 1
puts "ESTIMATE_DONE $n"
