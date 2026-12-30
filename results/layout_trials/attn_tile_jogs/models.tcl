# Compare two interconnects using exactly the same TT models as generate_abstract.
# attn_group is an outline. Do not use this model to qualify the tile.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] \
      ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) {
    read_liberty /macros/$m/results/asap7/$m/base/${m}_typ.lib
}
set b /work/results/asap7/attn_tile/base
read_db $b/6_final.odb
read_sdc $b/6_final.sdc
read_spef $b/6_final.spef
set_propagated_clock [all_clocks]
set_clock_latency -source 0 [all_clocks]
report_parasitic_annotation
write_abstract_lef -bloat_occupied_layers $b/attn_tile.lef
write_timing_model $b/attn_tile_typ.lib
set fd [open /tmp/trial/measured/plan.txt r]
set targets {}
while {[gets $fd row]>=0} {
    set n [get_nets [lindex $row 0]]
    if {[llength $n]!=1} {error "expected one net for $row"}
    lappend targets [lindex $n 0]
}
close $fd
if {[llength $targets]!=1264} {error "unexpected number of selected nets"}
foreach bound {max min} {
    report_checks -path_delay $bound -through $targets -group_path_count 2000 -endpoint_path_count 1 -format end -digits 5 > /work/end_$bound.txt
    report_checks -path_delay $bound -through $targets -fields {cap slew input_pins net} -digits 5 > /work/worst_$bound.txt
}
puts "TILE_MODELS [llength $targets] targeted"
