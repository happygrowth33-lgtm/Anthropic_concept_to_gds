# Screening only. Re-annotate the unchanged parent SPEF after same-width replacements.
# The later GDS and extraction checks have to validate attachment to the new pin shapes.
proc clock_trial {} {
    set db [ord::get_db]
    set top [ord::get_db_block]
    if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358595} {error "wrong parent"}
    set fh [open /tmp/model/plan.txt r]
    set changes 0
    while {[gets $fh row]>=0} {
        lassign $row name before after x y
        set cell [$top findInst $name]
        set newer [$db findMaster $after]
        if {$cell eq "NULL" || $newer eq "NULL"} {error "missing master or instance"}
        set master [$cell getMaster]
        set xy [$cell getLocation]
        set orient [$cell getOrient]
        set box [$cell getBBox]
        set bbox [list [$box xMin] [$box yMin] [$box xMax] [$box yMax]]
        set status [$cell getPlacementStatus]
        if {[$master getName] ne $before || $xy ne [list $x $y] || [$master getWidth]!=[$newer getWidth] || [$master getHeight]!=[$newer getHeight]} {error "site $name $xy $x $y"}
        foreach p {A Y VDD VSS} {set wires($p) [[[$cell findITerm $p] getNet] getName]}
        $cell swapMaster $newer
        if {[$cell getMaster] ne $newer || [$cell getLocation] ne $xy || [$cell getOrient] ne $orient} {error "bad replacement $name"}
        foreach p {A Y VDD VSS} {
            if {[[[$cell findITerm $p] getNet] getName] ne $wires($p)} {error "$name wiring changed"}
        }
        set box [$cell getBBox]
        if {$bbox ne [list [$box xMin] [$box yMin] [$box xMax] [$box yMax]] || $status ne [$cell getPlacementStatus]} {error "footprint $name changed"}
        puts "TRIAL_MASTER $name $before $after $wires(A) $wires(Y)"
        incr changes
    }
    close $fh
    if {!$changes || ![design_is_routed]} {error "unexpected route change"}
    # Stay within the in-memory timing screen. The full grid placement pass is
    # deferred for candidates that also pass the full internal timing comparison.
    if {[llength [$top getInsts]]!=358595} {error "changed cell count"}
    puts "SAME_BOUNDING_BOXES $changes"
    puts "CLOCK_REVIEW $changes"
}
set fh [open /tmp/window.tcl r]
set windows [read $fh]
close $fh
set key {eval [string range $original 0 [expr {$cut-1}]]}
if {[string first $key $windows]<0} {error "path script changed"}
set placed {
    set pre [string range $original 0 [expr {$cut-1}]]
    set readcmd {read_db $base.odb}
    if {[string first $readcmd $pre]<0} {error "signoff script changed"}
    eval [string map [list $readcmd "$readcmd\nclock_trial"] $pre]
}
eval [string map [list $key $placed] $windows]
foreach inst [get_cells *u_lane] {
    set who [get_full_name $inst]
    foreach mode {max min} {
        puts "CROSS $who $mode"
        report_checks -from $inst -to $link -path_delay $mode -format full_clock_expanded -fields {slew cap fanout} -digits 4
    }
}
puts "CLOCK_EVALUATED"
