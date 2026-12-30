# After the ORFS stage reload, check every modified guide before detailed route.
# EDGE_TRIAL designates a read-only directory containing trial.tsv.
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_b"} {error "wrong block"}
set expected {}
set file [open [file join $::env(EDGE_TRIAL) trial.tsv] r]
gets $file header
while {[gets $file row]>=0} {
    set name [lindex [split $row "\t"] 0]
    dict lappend expected $name $row
}
close $file
if {[dict size $expected]!=31} {error "wrong net count"}
set count 0
set taps 0
dict for {name wanted} $expected {
    set n [$db findNet $name]
    if {$n eq "NULL" || [$n getWire] ne "NULL"} {error "invalid $name"}
    set rows {}
    foreach g [$n getGuides] {
        set b [$g getBox]
        set term [$g isConnectedToTerm]
        lappend rows [join [list $name [[$g getLayer] getName] [[$g getViaLayer] getName] $term [$g isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
        incr count
        incr taps $term
    }
    if {[lsort $rows] ne [lsort $wanted]} {error "reloaded guide mismatch on $name"}
}
if {$count!=654 || $taps!=69} {error "incomplete guides"}
puts "VALIDATED_EDGE_B [dict size $expected] $count $taps"
