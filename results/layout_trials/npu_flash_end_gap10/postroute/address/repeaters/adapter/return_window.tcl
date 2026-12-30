# A bounded local DRC check. Keep every signal wire, special net and logic cell.
# Drop only distant passive physical cells in the in-memory copy. Never write it.
read_db /work/6_final.odb
set top [ord::get_db_block]
if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358799 || ![design_is_routed]} {error "incorrect block"}
set_routing_layers -signal M2-M7 -clock M2-M7
set title $::env(HOLD_BOX)
if {$title ne "adapter"} {error "unexpected check"}
set region {424000 1245500 431000 1260000}
lassign $region a b c d
set f [open /tmp/plan/sites.txt]
lassign [gets $f] label name filler x y ori launch load offset
close $f
set inst [$top findInst ${name}a]
if {[[$inst getMaster] getName] ne "HB1xp67_ASAP7_75t_R" || [$inst getLocation] ne [list [expr {$x+$offset}] $y]} {error "bad placement"}
if {$x<=$a+500 || $x+1188>=$c-500 || $y<=$b+500 || $y+270>=$d-500} {error "outside region"}
set n 1
set inside 1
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
if {[llength [$top getNets]]!=$nnet || [llength [$top getInsts]]+$count!=358799 || ![design_is_routed]} {error "routing changed"}
puts "WINDOW_PHYSICAL $title $halo $count $keep $inside $nnet"
set report /tmp/reports/$title.drc
if {[file exists $report]} {error "existing report"}
drt::check_drc -box $region -marker_name $title -output_file $report
puts "HOLD_DRC $title $region [file size $report]"
puts "HOLD_BOX_DONE $title $n"
