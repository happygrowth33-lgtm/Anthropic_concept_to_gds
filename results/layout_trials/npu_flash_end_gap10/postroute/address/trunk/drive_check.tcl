read_db /work/6_final.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_flash_end" || [llength [$b getInsts]]!=358662 || ![design_is_routed]} {error "incorrect database"}
set_routing_layers -signal M2-M7 -clock M2-M7
set boxes {outputs {246000 22000 331000 29000} lane2 {431000 1099000 444000 1108000} lane3a {599000 1101000 604000 1107000} lane3b {630000 1101000 643000 1107000}}
set n 0
foreach file {drive_plan hold_screen} {
    set f [open /tmp/code/measured/trunk/$file.txt]
    while {[gets $f line]>=0} {
        set inst [$b findInst [lindex $line 0]]
        set expected [expr {$file eq "drive_plan" ? "INVx2_ASAP7_75t_R" : "HB2xp67_ASAP7_75t_R"}]
        if {[[$inst getMaster] getName] ne $expected} {error "unexpected cell $line"}
        set box [$inst getBBox]
        set hit 0
        foreach {name xy} $boxes {
            lassign $xy a btm c d
            if {[$box xMin]>=$a && [$box yMin]>=$btm && [$box xMax]<=$c && [$box yMax]<=$d} {incr hit}
        }
        if {$hit!=1} {error "uncovered $line"}
        incr n
    }
    close $f
}
if {$n!=75} {error "incomplete checks"}
foreach {name region} $boxes {
    set report /work/$name.drc
    if {[file exists $report]} {error "existing report"}
    drt::check_drc -box $region -marker_name $name -output_file $report
    puts "LOCAL_CHECK $name $region bytes=[file size $report]"
    flush stdout
}
puts "DRIVE_CHECKED"
