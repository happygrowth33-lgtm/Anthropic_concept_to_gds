# Timing-only probe for eight configuration and three read paths plus two return drivers using the return-chain SPEF.
proc return_delay_test {} {
    set b [ord::get_db_block]
    set db [ord::get_db]
    if {[$b getName] ne "npu_flash_end" || [llength [$b getInsts]]!=358788 || ![design_is_routed]} {error "parent changed"}
    set fh [open /tmp/return.txt r]
    set changed 0
    while {[gets $fh line]>=0} {
        lassign $line name orig next x y
        set cfg [expr {$orig eq "INVx1_ASAP7_75t_R" && $next eq "INVxp33_ASAP7_75t_R"}]
        set rd [expr {$orig eq "INVx3_ASAP7_75t_R" && $next eq "INVx1_ASAP7_75t_R"}]
        set boost [expr {$orig eq "HB4xp67_ASAP7_75t_R" && $next eq "BUFx4_ASAP7_75t_R"}]
        if {!$cfg && !$rd && !$boost} {error "unexpected masters"}
        set inst [$b findInst $name]
        set m [$inst getMaster]
        set target [$db findMaster $next]
        if {[$m getName] ne $orig || [$inst getLocation] ne [list $x $y]} {error "unexpected $name"}
        if {[$m getWidth]-[$target getWidth]!=108*$rd || [$m getHeight]!=[$target getHeight]} {error "footprint changed"}
        set orient [$inst getOrient]
        foreach p {A Y VDD VSS} {set before($p) [[[$inst findITerm $p] getNet] getName]}
        $inst swapMaster $target
        if {[$inst getMaster] ne $target || [$inst getLocation] ne [list $x $y] || [$inst getOrient] ne $orient} {error "moved $name"}
        foreach p {A Y VDD VSS} {
            if {[[[$inst findITerm $p] getNet] getName] ne $before($p)} {error "$name changed wiring"}
        }
        puts "CONTROL_DELAY $name $before(A) $before(Y)"
        incr changed
    }
    close $fh
    if {$changed!=13 || ![design_is_routed]} {error "unexpected edit list"}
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
