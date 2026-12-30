# Export an isolated physical trial from a routed checkpoint.
read_db /tmp/routed.odb
set b [ord::get_db_block]
set n [llength [$b getInsts]]
if {[$b getName] ne "hbf_dat" || $n!=100181 || [llength [$b getNets]]!=94825 ||
    [llength [$b getBTerms]]!=4423 || ![design_is_routed]} {error "unexpected input"}
write_verilog /work/reopened.v
set fillers {FILLERxp5_ASAP7_75t_R FILLER_ASAP7_75t_R DECAPx1_ASAP7_75t_R DECAPx2_ASAP7_75t_R DECAPx4_ASAP7_75t_R DECAPx6_ASAP7_75t_R DECAPx10_ASAP7_75t_R}
filler_placement $fillers
check_placement
global_connect
set q [llength [$b getInsts]]
if {$q<=$n || [llength [$b getNets]]!=94825 || ![design_is_routed]} {error "routing after fill"}
puts "FILL_OK $n $q [expr {$q-$n}] [llength [$b getBTerms]]"
source /OpenROAD-flow-scripts/flow/scripts/deleteRoutingObstructions.tcl
deleteRoutingObstructions
write_verilog /work/filled.v -remove_cells $fillers
write_def /work/filled.def
write_abstract_lef -bloat_occupied_layers /work/hbf_dat.lef
puts "PHYSICAL_EXPORT_OK"
