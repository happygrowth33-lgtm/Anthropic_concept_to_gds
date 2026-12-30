# Run every original topology, placement and guide check before adding middle-layer cells.
source /tmp/code/closure/clock_branch/leaf_preflight.tcl
proc complete_landings {db prev} {
    set fh [open /tmp/code/closure/clock_branch/guide_fix/add.tsv r]
    gets $fh
    set used {}
    set logerrors 0
    set totals(M2) 0
    set totals(M6) 0
    set tech [ord::get_db_tech]
    while {[gets $fh row]>=0} {
        lassign [split $row "\t"] id metal x y u v flagged
        set net [$db findNet $id]
        if {$net eq "NULL" || ![dict exists $prev $id] || [dict exists $used $id]} {error "bad net $id"}
        if {$metal ni {M2 M6} || $u-$x!=570 || ($v-$y!=570 && $v!=139968)} {error "bad landing $id"}
        set pair {}
        foreach g [$net getGuides] {
            set box [$g getBox]
            if {[list [$box xMin] [$box yMin] [$box xMax] [$box yMax]] ne [list $x $y $u $v]} {continue}
            if {[[$g getViaLayer] getName] ne $metal} {continue}
            lappend pair [[$g getLayer] getName]
        }
        set target [expr {$metal eq "M2" ? "M1 M3" : "M5 M7"}]
        if {[lsort $pair] ne $target} {error "via pair $id $pair"}
        set layer [$tech findLayer $metal]
        set obj [odb::dbGuide_create $net $layer $layer [odb::new_Rect $x $y $u $v] 0]
        $obj setIsConnectedToTerm 0
        dict set used $id [join [list $id $metal $metal 0 0 $x $y $u $v] "\t"]
        incr totals($metal)
        incr logerrors $flagged
    }
    close $fh
    set count 0
    set taps 0
    dict for {id rows} $prev {
        set net [$db findNet $id]
        if {[dict exists $used $id]} {lappend rows [dict get $used $id]}
        set got {}
        foreach g [$net getGuides] {
            set b [$g getBox]
            set t [$g isConnectedToTerm]
            lappend got [join [list $id [[$g getLayer] getName] [[$g getViaLayer] getName] $t [$g isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
            incr taps $t
            incr count
        }
        if {[lsort $got] ne [lsort $rows]} {error "guide mismatch after landing $id"}
    }
    if {$totals(M2)!=428 || $totals(M6)!=3 || $logerrors!=424 || $count!=12981 || $taps!=1995} {error "wrong count"}
    if {[llength [$db getInsts]]!=64980} {error "changed placement"}
    puts "PROJECTED_GUIDES [dict size $prev] [dict size $used] $logerrors $count $taps"
    flush stdout
}
complete_landings $block $expected
