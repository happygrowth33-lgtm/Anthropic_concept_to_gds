# Change VDD only in the I126 reference. All 29,430 signal and supply nets keep their terminals.
read_db /tmp/input/6_final.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_flash_end" || [llength [$b getInsts]]!=358761 || [llength [$b getNets]]!=29430 || ![design_is_routed]} {error "wrong input"}
source /tmp/rebuild-power.tcl
write_def /work/control.def
set skip {}
foreach lib [[ord::get_db] getLibs] {
    foreach m [$lib getMasters] {
        if {[regexp {^(TAPCELL|DECAP|FILLER)} [$m getName]]} {lappend skip [$m getName]}
    }
}
write_verilog /work/control.v -remove_cells $skip
puts "POWER_ONLY_CHANGED"
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef /work/control.spef
puts "POWER_ONLY_EXTRACTED"
