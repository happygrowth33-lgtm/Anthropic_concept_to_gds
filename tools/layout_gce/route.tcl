# Isolated ASAP7 detailed routing. The ODB contains the global route guides.
set block $::env(LAYOUT_BLOCK)
set stage $::env(LAYOUT_STAGE)
set runtime [file normalize runtime]
set data [file normalize [file join inputs $block]]
set output [file normalize [file join results $block]]
file mkdir $output
set reference [dict create attn_group {87402 192672 554688} hbm_ctrl_ram {147357 345600 561600}]
lassign [dict get $reference $block] expected width height
source $runtime/asap7/liberty_suppressions.tcl
foreach f [lsort [glob $runtime/asap7/*.lib*]] { read_liberty $f }
foreach f [lsort [glob $data/*.lib]] { read_liberty $f }
read_db $data/5_1_grt.odb
read_sdc $data/5_1_grt.sdc
source $runtime/asap7/setRC.tcl
set_propagated_clock [all_clocks]
set db [ord::get_db_block]
set area [$db getDieArea]
set count [llength [$db getInsts]]
if {[$db getName] ne $block || $count != $expected || [$area xMax] != $width || [$area yMax] != $height} {
  error "Unexpected database [$db getName] $count [$area xMax] [$area yMax]"
}
if {![llength [all_clocks]]} {error "Missing SDC clocks"}
check_placement -verbose
set guides 0
foreach net [$db getNets] {
  incr guides [llength [$net getGuides]]
}
if {!$guides} {error "No global routes found in $block"}
puts "LAYOUT_CHECKED $block instances=$count guides=$guides clocks=[llength [all_clocks]]"
if {$stage eq "check"} {exit 0}
if {$stage ne "route"} {error "Unknown stage"}
utl::set_metrics_stage "detailedroute__{}"
detailed_route -output_drc $output/5_route_drc.rpt -output_maze $output/maze.log \
    -droute_end_iter 64 -verbose 1 -drc_report_iter_step 5
write_db $output/5_2_route.odb
write_sdc $output/5_2_route.sdc
set routed [design_is_routed]
puts "LAYOUT_CHECKPOINT $block routed=$routed"
check_antennas -report_file $output/drt_antennas.log
if {!$routed} {error "Unrouted nets in $block"}
