# Provisional views for a parent floorplan. Never use as extracted signoff.
set block $::env(BLOCK)
set stage $::env(CHECKPOINT)
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set lib $plat/lib/NLDM/asap7sc7p5t
source $plat/liberty_suppressions.tcl
foreach f [list {*}[glob ${lib}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] \
    ${lib}_INVBUF_RVT_TT_nldm_220122.lib.gz ${lib}_SEQ_RVT_TT_nldm_220123.lib] {read_liberty $f}
foreach f [glob /tmp/rams/*_TT.lib] {read_liberty $f}
foreach name $::env(CHILD_RUNS) {
    set m [lindex [split $name /] 0]
    set m [string range $m 0 [expr {[string first _asap7_ $m] - 1}]]
    read_liberty /tmp/runs/$name/results/asap7/$m/base/${m}_typ.lib
}
set root /tmp/runs/$::env(RUN_NAME)/results/asap7/$block/base
read_db $root/$stage.odb
read_sdc $root/$stage.sdc
set b [ord::get_db_block]
if {[$b getName] ne $block} {error "unexpected database"}
check_placement -verbose
set die [$b getDieArea]
puts "VIEW_INPUT $block $stage [llength [$b getBTerms]] [llength [$b getInsts]] [$die xMax] [$die yMax]"
write_abstract_lef -bloat_occupied_layers /tmp/out/$block.lef
set pins [open /tmp/out/terminals.tsv w]
puts $pins "pin\tdir\ttype\tlayer\txlo\tylo\txhi\tyhi"
foreach term [$b getBTerms] {
    set n 0
    foreach bp [$term getBPins] {
        foreach box [$bp getBoxes] {
            incr n
            puts $pins "[$term getName]\t[$term getIoType]\t[$term getSigType]\t[[$box getTechLayer] getName]\t[$box xMin]\t[$box yMin]\t[$box xMax]\t[$box yMax]"
        }
    }
    if {!$n} {error "missing pin [$term getName]"}
}
close $pins
source $plat/setRC.tcl
set_propagated_clock [get_clocks clk]
set_clock_latency -source 0 [all_clocks]
estimate_parasitics -placement
report_clock_latency -include_internal_latency -clocks clk -digits 3
report_checks -path_delay max -group_path_count 1 -digits 3
report_checks -path_delay min -group_path_count 1 -digits 3
write_timing_model /tmp/out/${block}_typ.lib
puts "CHILD_MODEL_OK $block $stage"
