# Inspect exact signal endpoints on the right edge of the post-repair global route.
read_db $::env(INPUT_ODB)
set block [ord::get_db_block]
if {[$block getName] ne "npu_hbm_end" || [$block getDbUnitsPerMicron] != 1000} {error "unexpected design"}
set x1 [[$block getDieArea] xMax]
set count 0
set f [open $::env(OUTPUT_TABLE) w]
foreach p [$block getBTerms] {
    if {[$p getSigType] in {POWER GROUND}} {continue}
    foreach b [$p getBPins] {
        foreach bb [$b getBoxes] {
            if {[$bb xMax]!=$x1} {continue}
            set net [$p getNet]
            if {[$net getSigType] in {POWER GROUND}} {continue}
            set id [$p getName]
            set y [expr {([$bb yMin]+[$bb yMax])/2}]
            puts $f [join [list PORT $id [$p getIoType] [[$bb getTechLayer] getName] [$bb xMin] $y [$net getName]] "\t"]
            incr count
            foreach it [$net getITerms] {
                lassign [$it getAvgXY] ok a b
                if {!$ok} {error "pin position unavailable for $id"}
                set cell [$it getInst]
                puts $f [join [list PIN $id [$it getIoType] [$cell getName] [[$cell getMaster] getName] [[$it getMTerm] getName] $a $b] "\t"]
            }
        }
    }
}
close $f
puts "EAST $count"
