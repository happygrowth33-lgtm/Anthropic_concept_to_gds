# A bounded local DRC check. Keep every signal wire, special net and logic cell.
# Drop only distant passive physical cells in the in-memory copy. Never write it.
read_db /work/6_final.odb
set top [ord::get_db_block]
if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358662 || ![design_is_routed]} {error "incorrect block"}
set_routing_layers -signal M2-M7 -clock M2-M7
set groups {register {430000 52000 503000 74000} inverter {301000 27000 367000 43000}}
set title $::env(WEST_BOX)
set region [dict get $groups $title]
lassign $region a b c d
set n 0
set inside 0
set f [open /tmp/plan/sites.txt]
while {[gets $f line]>=0} {
    lassign $line old new name fill x y ori track
    set inst [$top findInst $name]
    if {[[$inst getMaster] getName] ne "BUFx16f_ASAP7_75t_R" || [$inst getLocation] ne [list $x $y]} {error "bad location"}
    if {$x>=$a+500 && $y>=$b+500 && $x+1188<=$c-500 && $y+270<=$d-500} {incr inside}
    incr n
}
close $f
if {$inside!=[dict get {register 49 inverter 24} $title] || $n!=73} {error "invalid region"}
set halo 10000
set nnet [llength [$top getNets]]
set count 0
set keep 0
foreach inst [$top getInsts] {
    if {![regexp {^(DECAP|FILLER)} [[$inst getMaster] getName]]} {continue}
    set bb [$inst getBBox]
    if {[$bb xMax]>=$a-$halo && [$bb xMin]<=$c+$halo && [$bb yMax]>=$b-$halo && [$bb yMin]<=$d+$halo} {
        incr keep
        continue
    }
    foreach term [$inst getITerms] {
        if {[[$term getMTerm] getSigType] ni {GROUND POWER}} {error "active pin"}
        set net [$term getNet]
        if {$net ne "NULL" && [$net getName] ni {VDD VSS}} {error "unexpected supply"}
    }
    odb::dbInst_destroy $inst
    incr count
}
if {[llength [$top getNets]]!=$nnet || [llength [$top getInsts]]+$count!=358662 || ![design_is_routed]} {error "routing changed"}
puts "WINDOW_PHYSICAL $title $halo $count $keep $inside $nnet"
set report /tmp/reports/$title.drc
if {[file exists $report]} {error "existing report"}
drt::check_drc -box $region -marker_name $title -output_file $report
puts "WEST_DRC $title $region [file size $report]"
puts "WEST_BOX_DONE $title $n"
