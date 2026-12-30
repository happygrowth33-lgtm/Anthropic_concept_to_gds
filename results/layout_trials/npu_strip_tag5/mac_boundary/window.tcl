# Check a 5.4 x 2.43 micron window around the added tie cells and M2 wires.
# OpenROAD drt::check_drc takes database units. Do not save this in-memory check.
read_db /tmp/mac/tag5.odb
set b [ord::get_db_block]
if {[$b getName] ne "mac_tile_fp4_core" || [llength [$b getInsts]] != 56129 || [$b getDbUnitsPerMicron] != 1000} {error "bad MAC"}
foreach k {5 6 7} {
    set n [$b findNet mac_hidden_seg_tag_$k]
    set w [$n getWire]
    if {$w eq "NULL" || [llength [$n getITerms]] != 2} {error "missing tie wire $k"}
    puts "FIXED_WIRE $k endpoints [llength [$n getITerms]]"
}
if {[info exists inject_bridge] && $inject_bridge} {
    # Deliberate overlap with the M2 wires on both net 5 and net 6.
    set victim [$b findNet mac_hidden_y_tag_7]
    if {[$victim getWire] ne "NULL"} {error "unexpected wire"}
    set enc [odb::dbWireEncoder]
    $enc begin [odb::dbWire_create $victim]
    $enc newPath [[ord::get_db_tech] findLayer M2] ROUTED
    $enc addPoint 1134 2990907
    $enc addPoint 1809 2990907
    $enc end
    puts "INJECTED_BRIDGE 1134 1809 2990907"
}
set_routing_layers -signal M2-M7 -clock M2-M7
set window {0 2989710 5400 2992140}
set report /work/tags.drc
if {[file exists $report]} {error "existing DRC output"}
drt::check_drc -box $window -marker_name tags -output_file $report
puts "TAG_DRC_DONE $window [file size $report]"
