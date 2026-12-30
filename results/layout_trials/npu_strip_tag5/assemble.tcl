# Quick signal-only routing check with real child signal-pin coordinates.
# No power straps, fill, extraction or GDS are generated in this test.
set platform /OpenROAD-flow-scripts/flow/platforms/asap7/lef
read_lef -tech $platform/asap7_tech_1x_201209.lef
read_lef -library $platform/asap7sc7p5t_28_R_1x_220121a.lef
foreach m {mac_tile_fp4_core npu_act_seg npu_spine npu_hbm_end npu_mid_core npu_edge_a npu_edge_b} {
    read_lef -library /tmp/refs/$m/results/asap7/$m/base/$m.lef
}
read_verilog /work/results/asap7/npu_strip/base/1_2_yosys.v
link_design npu_strip
set file [open /proj/flow/npu_strip_place.txt]
lassign [gets $file] _ name x _ y
close $file
if {$name ne "npu_strip"} {error "wrong floorplan"}
initialize_floorplan -die_area [list 0 0 $x $y] -core_area [list 0 0 $x $y] -site asap7sc7p5t
proc find_macros {} {
    set result {}
    foreach obj [[ord::get_db_block] getInsts] {
        if {[[$obj getMaster] isBlock]} {lappend result $obj}
    }
    return $result
}
if {![llength [info commands place_macro]]} {proc place_macro {args} {error "no macro placer"}}
source /proj/flow/npu_strip_macros.tcl
source /proj/flow/npu_strip_rows.tcl
# Reuse the project's port positioning section. Supply straps do not exist in this trial.
set file [open /proj/flow/npu_strip_pins.tcl]
set code [read $file]
close $file
set index [string first "source /proj/flow/npu_strip_geo.tcl" $code]
if {$index < 0} {error "cannot determine port placement section"}
eval [string range $code $index end]
write_db /tmp/trial/placed.odb
puts "ASSEMBLED"
