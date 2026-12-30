# Read the actual global-route input. The detailed router may change the wire paths.
read_db /tmp/ref.odb
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_b" || [$db getDbUnitsPerMicron]!=1000} {error "unexpected block or scale"}
set pins [open /work/pins.tsv w]
set guides [open /work/guides.tsv w]
set cells [open /work/cells.tsv w]
puts $pins "net\tinst\tcell\tpin\tdir\tx\ty"
puts $guides "net\tmetal\tx0\ty0\tx1\ty1\tlocal"
puts $cells "inst\tcell\tx0\ty0\tx1\ty1\torient"
set tags [open /work/names.txt r]
set selected 0
while {[gets $tags key]>=0} {
    set n [$db findNet $key]
    if {$n eq "NULL"} {set n [$db findNet [string map [list {[} {\[} {]} {\]}] $key]]}
    if {$n eq "NULL"} {error "unknown $key"}
    incr selected
    foreach it [$n getITerms] {
        lassign [$it getAvgXY] ok x y
        if {!$ok} {error "no location $key"}
        set inst [$it getInst]
        puts $pins [join [list $key [$inst getName] [[$inst getMaster] getName] [[$it getMTerm] getName] [$it getIoType] $x $y] "\t"]
    }
    foreach term [$n getBTerms] {
        foreach pin [$term getBPins] {
            foreach b [$pin getBoxes] {
                set x [expr {([$b xMin]+[$b xMax])/2}]
                set y [expr {([$b yMin]+[$b yMax])/2}]
                puts $pins [join [list $key PORT [[$b getTechLayer] getName] [$term getName] [$term getIoType] $x $y] "\t"]
            }
        }
    }
    foreach g [$n getGuides] {
        set b [$g getBox]
        puts $guides [join [list $key [[$g getLayer] getName] [$b xMin] [$b yMin] [$b xMax] [$b yMax] [$g isConnectedToTerm]] "\t"]
    }
}
close $tags
close $guides
close $pins
set count 0
foreach inst [$db getInsts] {
    set b [$inst getBBox]
    if {[$b xMin]>235700 || [$b xMax]<232300 || [$b yMin]>3900} {continue}
    puts $cells [join [list [$inst getName] [[$inst getMaster] getName] [$b xMin] [$b yMin] [$b xMax] [$b yMax] [$inst getOrient]] "\t"]
    incr count
}
close $cells
set top [$db getDieArea]
puts "BOUNDARY [$top xMin] [$top yMin] [$top xMax] [$top yMax]"
puts "EDGE_WINDOW $selected $count"
