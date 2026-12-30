# Additional checks for the 2 f_v signal edits. Run after preflight.tcl.
set block [ord::get_db_block]
if {[$block getName] ne "npu_edge_a" || [llength [$block getInsts]]!=64928} {error "wrong control checkpoint"}
set root $::env(EDGE_CONTROLS)
set f [open $root/cuts.tsv r]
set removed 0
set expected {}
while {[gets $f row]>=0} {
    lassign [split $row "\t"] lane base src dst cells nets
    set n [$block findNet $base]
    if {$lane ni {2 3} || [dict exists $expected $base] || [llength [$n getITerms]]!=2 ||
        [[[$block findInst $src] findITerm Y] getNet] ne $n ||
        [[[$block findInst $dst] findITerm A] getNet] ne $n} {error "bad control net $base"}
    dict set expected $base {}
    foreach cell [split $cells ,] net [split $nets ,] {
        if {[$block findInst $cell] ne "NULL" || [$block findNet $net] ne "NULL"} {error "unapplied edit on $lane"}
        incr removed
    }
}
close $f
set f [open $root/trial.tsv r]
gets $f
while {[gets $f row]>=0} {
    set name [lindex [split $row "\t"] 0]
    if {![dict exists $expected $name]} {error "extra signal $name"}
    dict lappend expected $name $row
}
close $f
set guides 0
set ends 0
dict for {name rows} $expected {
    set net [$block findNet $name]
    set got {}
    foreach g [$net getGuides] {
        set b [$g getBox]
        set t [$g isConnectedToTerm]
        lappend got [join [list $name [[$g getLayer] getName] [[$g getViaLayer] getName] $t [$g isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
        incr guides
        incr ends $t
    }
    if {[lsort $rows] ne [lsort $got]} {error "different route $name"}
}
if {[dict size $expected]!=2 || $removed!=10 || $guides!=16 || $ends!=4} {error "incomplete control validation"}
set f [open $root/valid.tsv r]
gets $f
set links 0
while {[gets $f row]>=0} {
    lassign [split $row "\t"] lane depth name driver fanout length count sink pin model kind x y
    set net [$block findNet $name]
    set load [$block findInst $sink]
    if {[$net getWire] ne "NULL" || [[$load getMaster] getName] ne $model || [[$load findITerm $pin] getNet] ne $net} {error "changed sink $sink"}
    if {$depth==0} {
        if {[[$block findBTerm $driver] getNet] ne $net || [llength [$net getBTerms]]!=1 || [llength [$net getITerms]]!=$fanout} {error "control input"}
    } else {
        if {[[[$block findInst $driver] findITerm Y] getNet] ne $net || [llength [$net getBTerms]]!=0 || [llength [$net getITerms]]!=$fanout+1} {error "control driver"}
    }
    incr links
}
close $f
if {$links!=110} {error "wrong link count"}
puts "VALIDATED_CONTROLS $links $removed $guides $ends"
