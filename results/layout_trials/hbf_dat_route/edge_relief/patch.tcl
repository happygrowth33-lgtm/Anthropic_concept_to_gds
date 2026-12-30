# Run with /work containing original.tsv and trial.tsv. Change only the chosen
# guide lists in memory. Save to a separate file and check in a clean session.
set reopen [expr {[info exists reopen] && $reopen}]
set trial /tmp/local/trial.odb
if {$reopen} {
    read_db $trial
} else {
    if {[file exists $trial]} {error "existing trial"}
    read_db /tmp/db/5_1_grt.odb
}
set top [ord::get_db_block]
if {[$top getName] ne "hbf_dat" || [llength [$top getInsts]] != 100181 ||
    [llength [$top getNets]] != 94825 || [llength [$top getBTerms]] != 4423} {error "wrong database"}

proc grouped {path} {
    set fp [open $path]
    gets $fp
    set out {}
    while {[gets $fp row]>=0} {
        set item [split $row "\t"]
        if {[llength $item]!=9} {error "bad row"}
        dict lappend out [lindex $item 0] [lrange $item 1 end]
    }
    close $fp
    return $out
}
proc capture {net} {
    set records {}
    foreach g [$net getGuides] {
        set r [$g getBox]
        lappend records [list [[$g getLayer] getName] [[$g getViaLayer] getName] [$g isConnectedToTerm] [$g isCongested] [$r xMin] [$r yMin] [$r xMax] [$r yMax]]
    }
    return [lsort $records]
}
set before [grouped /work/original.tsv]
set after [grouped /work/trial.tsv]
if {[dict size $before]==0 || [lsort [dict keys $before]] ne [lsort [dict keys $after]]} {error "bad selection"}
set tech [ord::get_db_tech]
foreach a {M1 M2 M3 M4 M5 M6 M7} {set lay($a) [$tech findLayer $a]}
set ntap 0
set nold 0
set nnew 0
if {!$reopen} {
    write_verilog /work/before.v
    write_guides /work/before.guide
}
dict for {key old} $before {
    set net [$top findNet $key]
    if {$net eq "NULL" || [$net getSigType] ne "SIGNAL" || [$net getWire] ne "NULL" ||
        [llength [$net getBTerms]] || [string match "clk*" $key]} {error "unsafe net $key"}
    set new [dict get $after $key]
    set from [lsort [lsearch -all -inline -index 2 $old 1]]
    set to [lsort [lsearch -all -inline -index 2 $new 1]]
    if {$from ne $to || [llength [$net getITerms]]!=[llength $to]} {error "changed terminal $key"}
    incr ntap [llength $to]
    incr nold [llength $old]
    incr nnew [llength $new]
    if {!$reopen} {
        if {[capture $net] ne [lsort $old]} {error "stale guide input $key"}
        $net clearGuides
        foreach rec $new {
            lassign $rec a b t c x y u v
            if {$c!=0 || ($t && ($a ne "M1" || $b ne "M2"))} {error "bad terminal"}
            set g [odb::dbGuide_create $net $lay($a) $lay($b) [odb::new_Rect $x $y $u $v] $c]
            if {$g eq "NULL"} {error "guide creation failed"}
            $g setIsConnectedToTerm $t
        }
    }
    if {[capture $net] ne [lsort $new]} {error "guide mismatch $key"}
}
puts "HBF_GUIDES $reopen [dict size $before] $ntap $nold $nnew"
if {!$reopen} {
    write_db $trial
    puts "PATCH_SAVED"
} else {
    write_verilog /work/after.v
    write_guides /work/after.guide
    puts "REOPENED"
    check_placement -placeable -verbose
    puts "PLACEMENT_OK"
}
