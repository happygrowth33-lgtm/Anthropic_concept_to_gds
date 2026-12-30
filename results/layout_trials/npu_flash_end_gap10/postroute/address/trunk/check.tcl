# These small regions cover the changed clock cells and the two new nets only.
read_db /work/6_final.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_flash_end" || [llength [$b getInsts]]!=358597 || ![design_is_routed]} {error "incorrect database"}
set_routing_layers -signal M2-M7 -clock M2-M7
set fh [open /tmp/model/plan.txt r]
set count 0
while {[gets $fh line]>=0} {
    lassign $line name old new x y
    set inst [$b findInst $name]
    if {[[$inst getMaster] getName] ne $new || [$inst getLocation] ne [list $x $y]} {error "plan changed"}
    lassign [list [$inst getBBox]] box
    set found 0
    foreach {x0 y0 x1 y1} {0 19000 5600 80500 0 1248000 5600 1255000} {
        if {[$box xMin]>=$x0 && [$box xMax]<=$x1 && [$box yMin]>=$y0 && [$box yMax]<=$y1} {incr found}
    }
    if {$found!=1} {error "uncovered clock cell $name $x $y"}
    incr count
}
close $fh
if {$count!=31} {error "expect 31 cell substitutions"}
foreach name {trunk returns csr} region {{0 1190000 6500 1194500} {0 19000 5600 80500} {0 1248000 5600 1255000}} {
    set report /work/$name.drc
    if {[file exists $report]} {error "existing report"}
    drt::check_drc -box $region -marker_name $name -output_file $report
    puts "LOCAL_CHECK $name $region bytes=[file size $report]"
    flush stdout
}
puts "TRUNK_CHECKED"
