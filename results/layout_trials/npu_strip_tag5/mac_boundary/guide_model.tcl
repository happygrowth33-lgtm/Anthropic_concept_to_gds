# Estimation-only copy. Fixed DB wires can cause OpenROAD to regard the entire
# block as detailed, which blocks RC estimation on its saved global guides.
# Model only the three new constant nets by their enclosing 570 nm GCells.
read_db /tmp/mac/tag5.odb
set b [ord::get_db_block]
set tech [ord::get_db_tech]
set m1 [$tech findLayer M1]
set m2 [$tech findLayer M2]
if {[$b getName] ne "mac_tile_fp4_core" || [llength [$b getInsts]] != 56129} {error "wrong DB"}
foreach {k a x y} {5 1431 675 2990907 6 2025 1593 2990907 7 2835 3321 2991213} {
    set n [$b findNet mac_hidden_seg_tag_$k]
    if {[$n getWire] eq "NULL" || [llength [$n getGuides]] || [llength [$n getITerms]]!=2 ||
        [[[$b findInst mac_tag_tie_$k] findITerm L] getNet] ne $n} {error "unexpected net $k"}
    odb::dbWire_destroy [$n getWire]
    set yl [expr {($y/570)*570}]
    set yh [expr {$yl+570}]
    set xl [expr {(min($a,$x)/570)*570}]
    set xh [expr {(max($a,$x)/570+1)*570}]
    if {$xh-$xl!=1140} {error "unexpected span"}
    foreach px [list $a $x] {
        set l [expr {($px/570)*570}]
        set r [odb::new_Rect $l $yl [expr {$l+570}] $yh]
        set g [odb::dbGuide_create $n $m1 $m2 $r 0]
        $g setIsConnectedToTerm 1
    }
    set g [odb::dbGuide_create $n $m2 $m2 [odb::new_Rect $xl $yl $xh $yh] 0]
    $g setIsConnectedToTerm 0
    if {[llength [$n getGuides]]!=3 || [$n getWire] ne "NULL"} {error "bad guides on $k"}
    puts "TAG_GUIDES $k $xl $yl $xh $yh"
}
write_db /tmp/mac/guided.odb
puts "GUIDE_MODEL_READY"
