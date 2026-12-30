# Timing-only probe on nine paths in a copy of the re-extracted clock trial.
proc return_delay_test {} {
    set b [ord::get_db_block]
    set db [ord::get_db]
    if {[$b getName] ne "npu_flash_end" || [llength [$b getInsts]]!=358597 || ![design_is_routed]} {error "parent changed"}
    set fh [open /tmp/return.txt r]
    set changed 0
    while {[gets $fh line]>=0} {
        lassign $line name orig next x y
        if {$orig ne "BUFx2_ASAP7_75t_R" || $next ne "HB2xp67_ASAP7_75t_R"} {error "unexpected masters"}
        set inst [$b findInst $name]
        set m [$inst getMaster]
        set target [$db findMaster $next]
        if {[$m getName] ne $orig || [$inst getLocation] ne [list $x $y]} {error "unexpected $name"}
        if {[$m getWidth]!=[$target getWidth] || [$m getHeight]!=[$target getHeight]} {error "footprint changed"}
        set orient [$inst getOrient]
        foreach p {A Y VDD VSS} {set before($p) [[[$inst findITerm $p] getNet] getName]}
        $inst swapMaster $target
        if {[$inst getMaster] ne $target || [$inst getLocation] ne [list $x $y] || [$inst getOrient] ne $orient} {error "moved $name"}
        foreach p {A Y VDD VSS} {
            if {[[[$inst findITerm $p] getNet] getName] ne $before($p)} {error "$name changed wiring"}
        }
        puts "RETURN_DELAY $name $before(A) $before(Y)"
        incr changed
    }
    close $fh
    if {$changed!=9 || ![design_is_routed]} {error "unexpected edit list"}
}
set fh [open /tmp/window.tcl r]
set program [read $fh]
close $fh
set hook {eval [string range $original 0 [expr {$cut-1}]]}
if {[string first $hook $program]<0} {error "missing STA hook"}
set replacement {
    set text [string range $original 0 [expr {$cut-1}]]
    set before {read_db $base.odb}
    if {[string first $before $text]<0} {error "missing read_db"}
    eval [string map [list $before "$before\nreturn_delay_test"] $text]
}
eval [string map [list $hook $replacement] $program]
set first [string first {proc over_limit} $original]
set last [string first {say registers} $original $first]
if {$first<1 || $last<=$first} {error "check script changed"}
eval [string range $original $first [expr {$last-1}]]
puts "HOLD_SCREEN $corner"
