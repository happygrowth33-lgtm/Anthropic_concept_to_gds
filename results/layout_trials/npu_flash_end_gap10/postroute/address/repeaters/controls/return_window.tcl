# A bounded local DRC check. Keep every signal wire, special net and logic cell.
# Drop only distant passive physical cells in the in-memory copy. Never write it.
read_db /work/6_final.odb
set top [ord::get_db_block]
if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358797 || ![design_is_routed]} {error "incorrect block"}
set_routing_layers -signal M2-M7 -clock M2-M7
set title $::env(HOLD_BOX)
set regions {east {551000 1098000 604000 1110000} control {552000 1317000 557000 1327000} read {130000 38500 135000 41400}}
set region [dict get $regions $title]
lassign $region a b c d
set n 0
set inside 0
set f [open /tmp/plan/sites.txt]
while {[gets $f line]>=0} {
    lassign $line label name filler x y ori launch load
    foreach tag {a b} off {216 594} {
        set inst [$top findInst $name$tag]
        if {[[$inst getMaster] getName] ne "HB4xp67_ASAP7_75t_R" || [$inst getLocation] ne [list [expr {$x+$off}] $y]} {error "moved insertion"}
    }
    if {$x>$a+500 && $y>$b+500 && $x+1188<$c-500 && $y+270<$d-500} {incr inside}
    incr n
}
close $f
set f [open /tmp/plan/edit.txt]
while {[gets $f line]>=0} {
    lassign $line name orig target x y row
    set inst [$top findInst $name]
    if {[[$inst getMaster] getName] ne $target || [$inst getLocation] ne [list $x $y]} {error "moved edit"}
    if {$x>$a+500 && $y>$b+500 && $x+378<$c-500 && $y+270<$d-500} {incr inside}
    incr n
}
close $f
if {$n!=15 || $inside!=[dict get {east 4 control 8 read 3} $title]} {error "bad region"}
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
if {[llength [$top getNets]]!=$nnet || [llength [$top getInsts]]+$count!=358797 || ![design_is_routed]} {error "routing changed"}
puts "WINDOW_PHYSICAL $title $halo $count $keep $inside $nnet"
set report /tmp/reports/$title.drc
if {[file exists $report]} {error "existing report"}
drt::check_drc -box $region -marker_name $title -output_file $report
puts "HOLD_DRC $title $region [file size $report]"
puts "HOLD_BOX_DONE $title $n"
