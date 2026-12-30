# Fresh RC for the rerouted variant. Requires a clean detailed-route run.
source /tmp/diag/libraries.tcl
read_db /tmp/out/5_2_route.odb
read_sdc /tmp/out/5_2_route.sdc
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
set db [ord::get_db_block]
if {[$db getName] ne "npu_act_seg"} {error "unexpected block"}
set changed {}
foreach i [$db getInsts] {
    if {![regexp {^act_boost_[0-9]+$} [$i getName]]} {continue}
    foreach k {A Y} {
        set net [[$i findITerm $k] getNet]
        if {$net eq "NULL" || [$net getWire] eq "NULL"} {error "missing reroute"}
        dict set changed [$net getName] 1
    }
}
if {[dict size $changed]!=5526} {error "incorrect number of ECO nets"}
filler_placement "FILLERxp5_ASAP7_75t_R FILLER_ASAP7_75t_R DECAPx1_ASAP7_75t_R DECAPx2_ASAP7_75t_R DECAPx4_ASAP7_75t_R DECAPx6_ASAP7_75t_R DECAPx10_ASAP7_75t_R"
global_connect
check_placement -placeable -verbose
write_db /tmp/out/refilled.odb
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef /tmp/out/refilled.spef
puts "FRESH_RC_DONE [dict size $changed]"
