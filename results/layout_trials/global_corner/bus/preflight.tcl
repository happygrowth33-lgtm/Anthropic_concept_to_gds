# Re-read the isolated GRT candidate before starting ORFS detailed routing.
set block [ord::get_db_block]
if {[$block getName] ne "npu_edge_a"} {error "unexpected block"}
set root $::env(EDGE_TRIAL)
set netlist [open $root/links.tsv r]
gets $netlist
set links 0
set endpoints 0
while {[gets $netlist row]>=0} {
    lassign [split $row "\t"] bit stage net driver x y sink u v pin model
    set n [$block findNet $net]
    set load [$block findInst $sink]
    if {$n eq "NULL" || $load eq "NULL" || [[$load getMaster] getName] ne $model} {error "missing $bit $stage"}
    if {[[$load findITerm $pin] getNet] ne $n} {error "sink $bit $stage"}
    if {$stage==0} {
        if {[llength [$n getBTerms]]!=1 || [llength [$n getITerms]]!=1 || [[$block findBTerm $driver] getNet] ne $n} {error "port $bit"}
    } else {
        if {[llength [$n getBTerms]] || [llength [$n getITerms]]!=2 || [[[$block findInst $driver] findITerm Y] getNet] ne $n} {error "driver $bit $stage"}
    }
    if {[$load isBlock]} {incr endpoints}
    incr links
}
close $netlist
set changed {}
set removed 0
set f [open $root/cuts.tsv r]
while {[gets $f row]>=0} {
    lassign [split $row "\t"] bit base src sink cells nets
    if {[dict exists $changed $base]} {error "duplicate $base"}
    dict set changed $base 1
    foreach cell [split $cells ,] net [split $nets ,] {
        if {[$block findInst $cell] ne "NULL" || [$block findNet $net] ne "NULL"} {error "unapplied edit $bit"}
        incr removed
    }
}
close $f
set expected {}
set f [open $root/trial.tsv r]
gets $f
while {[gets $f row]>=0} {
    set name [lindex [split $row "\t"] 0]
    dict lappend expected $name $row
}
close $f
if {[lsort [dict keys $expected]] ne [lsort [dict keys $changed]]} {error "mismatched planned nets"}
set count 0
set taps 0
dict for {name rows} $expected {
    set n [$block findNet $name]
    if {$n eq "NULL" || [$n getWire] ne "NULL"} {error "invalid $name"}
    set got {}
    foreach g [$n getGuides] {
        set b [$g getBox]
        set t [$g isConnectedToTerm]
        lappend got [join [list $name [[$g getLayer] getName] [[$g getViaLayer] getName] $t [$g isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
        incr count
        incr taps $t
    }
    if {[lsort $rows] ne [lsort $got]} {error "guide mismatch on $name"}
}
if {$links+ $removed != 36320 || $taps!=2*[dict size $expected] || $endpoints!=2048} {error "incomplete"}
check_placement -verbose
puts "VALIDATED_EDGE_A $links $endpoints [dict size $expected] $removed $count $taps"
