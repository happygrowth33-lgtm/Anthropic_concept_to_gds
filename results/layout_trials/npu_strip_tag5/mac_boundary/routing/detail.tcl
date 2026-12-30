# Run only in a fresh scratch directory with the physical input mounted read-only.
foreach output {5_2_route.odb 5_2_route.sdc 5_route_drc.rpt run.def} {
    if {[file exists /work/$output]} {error "would overwrite $output"}
}
source /tmp/design/input.tcl
set bad [check_placement -placeable -verbose]
if {$bad ne "" && $bad ne "0"} {error "full placement check $bad"}
puts "MAC_PLACEMENT_OK"
set_propagated_clock [all_clocks]
flush stdout
detailed_route -output_drc /work/5_route_drc.rpt -output_maze /work/maze.log -droute_end_iter 64 -verbose 1 -drc_report_iter_step 5
set markers [detailed_route_num_drvs]
set complete [design_is_routed]
set missing 0
foreach net [$b getNets] {
    if {[$net getSigType] ni {POWER GROUND} &&
        [llength [$net getBTerms]]+[llength [$net getITerms]]>1 && [$net getWire] eq "NULL"} {incr missing}
}
puts "MAC_ROUTE markers=$markers missing=$missing complete=$complete"
write_db /work/5_2_route.odb
write_sdc -no_timestamp /work/5_2_route.sdc
write_def /work/run.def
foreach k {5 6 7} {
    set n [$b findNet mac_hidden_seg_tag_$k]
    if {[$n getWire] eq "NULL" || [llength [$n getITerms]]!=2 ||
        [[$b findInst mac_tag_tie_$k] findITerm L] ni [$n getITerms]} {error "missing constant $k"}
}
if {$markers || $missing || !$complete} {error "review MAC route"}
check_antennas -report_file /work/drt_antennas.log
puts "MAC_ROUTE_CLEAN"
