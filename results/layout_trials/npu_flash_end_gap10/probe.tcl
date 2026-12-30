# Compare real, snapped macro geometry and facing two-pin connections in the two CTS checkpoints.
read_db $::env(CTS_DB)
set db [ord::get_db_block]
check_placement -placeable -verbose
puts "PLACEMENT_OK [$db getDbUnitsPerMicron]"
foreach i [$db getInsts] {
    if {![[$i getMaster] isBlock]} {continue}
    set box [$i getBBox]
    puts "MACRO [[$i getMaster] getName] [$i getName] [$box xMin] [$box yMin] [$box xMax] [$box yMax] [$i getOrient]"
}
foreach n [$db getNets] {
    if {[$n getSigType] ne "SIGNAL" || [llength [$n getITerms]] != 2 || [llength [$n getBTerms]]} {continue}
    set pins {}
    set macro 0
    foreach it [$n getITerms] {
        set i [$it getInst]
        if {[[$i getMaster] isBlock]} {set macro 1}
        lassign [$it getAvgXY] valid x y
        if {!$valid} {continue}
        lappend pins [join [list [$i getName] [[$i getMaster] getName] [[$it getMTerm] getName] $x $y] ,]
    }
    if {$macro && [llength $pins] == 2} {puts "NET [join $pins |]"}
}
puts "PROBE_END"
