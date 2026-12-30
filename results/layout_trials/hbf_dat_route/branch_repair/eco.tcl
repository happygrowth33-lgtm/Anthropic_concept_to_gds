# Work in a private copy of the 73-net DB. Validate every hop at the database level.
set reopen [expr {[info exists reopen] && $reopen}]
set trial /tmp/local/trial.odb
if {$reopen} {
    read_db $trial
} else {
    if {[file exists $trial]} {error "existing ECO"}
    read_db /tmp/reference/trial.odb
}
set top [ord::get_db_block]
if {[$top getName] ne "hbf_dat" || [llength [$top getBTerms]]!=4423} {error "wrong database"}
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
set tech [ord::get_db_tech]
foreach a {M1 M2 M3 M4 M5 M6 M7} {set lay($a) [$tech findLayer $a]}
proc check_net {name guides} {
    global top
    set net [$top findNet $name]
    if {$net eq "NULL" || [$net getSigType] ne "SIGNAL" || [$net getWire] ne "NULL" ||
        [llength [$net getBTerms]] || [llength [$net getITerms]]!=2 ||
        [capture $net] ne [lsort $guides]} {error "incorrect point-to-point net $name"}
    return $net
}
proc assert_pin {it key} {
    if {$it eq "NULL" || [$it getNet] eq "NULL" || [[$it getNet] getName] ne $key} {
        error "missing connection $key"
    }
}
set removed [expr {[dict size $before]-[dict size $after]}]
proc check_counts {minus} {
    global top
    if {[llength [$top getInsts]]!=100181-$minus || [llength [$top getNets]]!=94825-$minus} {
        error "unexpected object count"
    }
}
if {!$reopen} {
    check_counts 0
    dict for {key g} $before {check_net $key $g}
}
set file [open /work/chains.tsv]
set visits {}
set n 0
while {[gets $file line]>=0} {
    lassign [split $line "\t"] bit first launch pin sink instances outputs
    set cells [split $instances ,]
    set nets [split $outputs ,]
    if {[llength $cells]!=[llength $nets] || ![llength $cells]} {error "bad chain"}
    set src [$top findInst [string map [list {[} {\[} {]} {\]}] $launch]]
    if {$src eq "NULL"} {error "launch $launch"}
    set dst [$top findInst $sink]
    if {$dst eq "NULL"} {error "endpoint $sink"}
    assert_pin [$src findITerm $pin] $first
    set endpoint [$dst findITerm A]
    set keep [$top findNet $first]
    set key $first
    lappend visits $key
    foreach name $cells out $nets {
        set inst [$top findInst $name]
        if {!$reopen} {
            if {$inst eq "NULL" || [[$inst getMaster] getName] ne "BUFx2_ASAP7_75t_R" ||
                ![regexp {^hold[0-9]+$} $name]} {error "unsafe deletion $name"}
            assert_pin [$inst findITerm A] $key
            assert_pin [$inst findITerm Y] $out
        } elseif {$inst ne "NULL" || [$top findNet $out] ne "NULL"} {error "retained $name"}
        set key $out
        incr n
        lappend visits $key
    }
    set records [dict get $after $first]
    if {!$reopen} {
        assert_pin $endpoint $key
        $endpoint disconnect
        foreach name $cells {odb::dbInst_destroy [$top findInst $name]}
        foreach out $nets {
            set net [$top findNet $out]
            if {[llength [$net getITerms]]} {error "extra sink on $out"}
            $net clearGuides
            odb::dbNet_destroy $net
        }
        $endpoint connect $keep
        if {[capture $keep] ne [lsort $records]} {
            $keep clearGuides
            foreach rec $records {
                lassign $rec a b t c x y u v
                if {$c!=0 || ($t && ($a ne "M1" || $b ne "M2"))} {error "bad terminal"}
                set g [odb::dbGuide_create $keep $lay($a) $lay($b) [odb::new_Rect $x $y $u $v] $c]
                if {$g eq "NULL"} {error "guide creation failed"}
                $g setIsConnectedToTerm $t
            }
        }
    }
    assert_pin $endpoint $first
    assert_pin [$src findITerm $pin] $first
    check_net $first $records
    puts "ADDRESS_CONNECTED $bit $launch/$pin $sink/A $first [llength $cells]"
}
close $file
if {[lsort $visits] ne [lsort [dict keys $before]] || $n!=$removed} {error "incomplete patch"}
check_counts $removed
if {!$reopen} {
    write_db $trial
    puts "PATCH_SAVED $removed"
} else {
    write_verilog /work/after.v
    write_guides /work/after.guide
    puts "REOPENED $removed"
    check_placement -placeable -verbose
    puts "PLACEMENT_OK"
}
