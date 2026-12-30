# Cover the complete set of changed cells and M2 cut intervals.
read_db /work/6_final.odb
set top [ord::get_db_block]
if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358662 || ![design_is_routed]} {error "incorrect block"}
set_routing_layers -signal M2-M7 -clock M2-M7
set groups {register {430000 52000 503000 74000} inverter {301000 27000 367000 43000}}
set n 0
set f [open /tmp/plan/sites.txt]
while {[gets $f line]>=0} {
    lassign $line old new name fill x y ori track
    set inst [$top findInst $name]
    if {[[$inst getMaster] getName] ne "BUFx16f_ASAP7_75t_R" || [$inst getLocation] ne [list $x $y]} {error "bad location"}
    set covered 0
    foreach {title region} $groups {
        lassign $region a b c d
        if {$x>=$a+500 && $y>=$b+500 && $x+1188<=$c-500 && $y+270<=$d-500} {incr covered}
    }
    if {$covered!=1} {error "missing region $name $x $y"}
    incr n
}
close $f
foreach {title region} $groups {
    # Restrict this process to one box. The complete placement coverage check above still runs.
    if {$title ne $::env(WEST_BOX)} {continue}
    set report /work/$title.drc
    if {[file exists $report]} {error "existing report $report"}
    drt::check_drc -box $region -marker_name $title -output_file $report
    puts "WEST_DRC $title $region [file size $report]"
}
if {$::env(WEST_BOX) ni {register inverter}} {error "unknown box"}
puts "WEST_BOX_DONE $::env(WEST_BOX) $n"
