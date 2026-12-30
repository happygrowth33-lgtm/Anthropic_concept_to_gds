read_db /tmp/local/trial.odb
set db [ord::get_db_block]
if {[$db getName] ne "hbf_dat" || [llength [$db getInsts]]!=100088 || [llength [$db getNets]]!=94732} {error "bad input"}
set f [open /tmp/input/driver/pick.txt]
set picked [split [string trim [read $f]] "\n"]
close $f
set fp [open /work/pins.tsv w]
set area [open /work/rows.tsv w]
set guide [open /work/trees.tsv w]
set sites {}
set seen {}
foreach i $picked {
    set inst [$db findInst $i]
    if {$inst eq "NULL"} {error "missing $i"}
    set box [$inst getBBox]
    dict set sites [$box yMin] 1
    if {$i eq "place21200"} {dict set sites [expr {[$box yMin]-270}] 1; dict set sites [expr {[$box yMin]-540}] 1}
    puts "DRIVE $i [[$inst getMaster] getName] [$inst getOrient] [$box xMin] [$box yMin] [$box xMax]"
    foreach it [$inst getITerms] {
        if {[[$it getMTerm] getSigType] ne "SIGNAL"} {continue}
        set n [$it getNet]
        set k [$n getName]
        lassign [$it getAvgXY] ok x y
        if {!$ok} {error "no pin location"}
        puts $fp [join [list $i [[$it getMTerm] getName] $k $x $y [llength [$n getITerms]]] "\t"]
        if {[dict exists $seen $k]} {continue}
        dict set seen $k 1
        foreach g [$n getGuides] {
            set b [$g getBox]
            puts $guide [join [list $k [[$g getLayer] getName] [[$g getViaLayer] getName] [$g isConnectedToTerm] [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
        }
    }
}
foreach inst [$db getInsts] {
    set b [$inst getBBox]
    if {[dict exists $sites [$b yMin]] || [[$inst getMaster] isBlock]} {
        puts $area [join [list [$inst getName] [$b xMin] [$b yMin] [$b xMax] [$b yMax] [$inst getOrient]] "\t"]
    }
}
close $area
close $guide
close $fp
puts "GEOMETRY_OK [llength $picked]"
