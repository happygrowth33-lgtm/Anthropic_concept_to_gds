set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "wrong design"}
set dst $::env(RAM_CHANGE)
set tech [ord::get_db_tech]
for {set i 1} {$i<=7} {incr i} {set layer(M$i) [$tech findLayer M$i]}
proc groups {file} {
    set h [open $file r]
    gets $h header
    set group {}
    while {[gets $h line]>=0} {
        set row [split $line "\t"]
        if {[llength $row]!=9} {error "incomplete row"}
        dict lappend group [lindex $row 0] [lrange $row 1 end]
    }
    close $h
    return $group
}
set baseline [groups $dst/original.tsv]
set planned [groups $dst/trial.tsv]
if {[lsort [dict keys $baseline]] ne [lsort [dict keys $planned]] || ![dict size $baseline]} {error "selection"}
set num 0
set taps 0
dict for {name rows} $planned {
    set net [$db findNet $name]
    if {$net eq "NULL" || [$net getWire] ne "NULL" || [$net getSigType] ni {SIGNAL CLOCK} || [llength [$net getBTerms]]} {error "invalid $name"}
    if {![regexp {^clknet_leaf_[12367]_clk$} $name]} {error "not a selected leaf $name"}
    set old {}
    set from {}
    set to {}
    foreach g [$net getGuides] {
        set b [$g getBox]
        set v [list [[$g getLayer] getName] [[$g getViaLayer] getName] [$g isConnectedToTerm] [$g isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]]
        lappend old $v
        if {[lindex $v 2]} {lappend from $v}
    }
    if {[lsort $old] ne [lsort [dict get $baseline $name]]} {error "baseline mismatch $name"}
    $net clearGuides
    foreach row $rows {
        lassign $row a b t c x y u v
        if {$c!=0} {error "congestion flag"}
        if {$t} {lappend to $row}
        set g [odb::dbGuide_create $net $layer($a) $layer($b) [odb::new_Rect $x $y $u $v] $c]
        if {$g eq "NULL"} {error "guide creation $name"}
        $g setIsConnectedToTerm $t
        incr num
        incr taps $t
    }
    # The replacement output has two horizontal M1 segments from +310 to +1602 nm.
    if {$name eq "clknet_leaf_2_clk" && [lsort $from] ne [lsort $to]} {
        set gate [$db findInst clkbuf_leaf_2_clk]
        if {[$gate getLocation] ne {262440 106650} || [$gate getOrient] ne "MX" ||
            [[$gate findITerm Y] getNet] ne $net} {error "wrong output access"}
        set k [lsearch -exact $from {M1 M2 1 0 263340 106590 263910 107160}]
        if {$k<0} {error "missing original tap"}
        foreach candidate $to {
            if {[lindex $candidate 0] ne "M1"} continue
            if {$candidate ni {{M1 M2 1 0 262770 106590 263340 107160} {M1 M2 1 0 262200 106590 262770 107160}}} {error "output tap"}
            lset from $k $candidate
        }
    }
    if {[llength $to] ni {5 6} || [lsort $from] ne [lsort $to]} {error "terminal mismatch $name"}
}
puts "LEAF_GUIDES [dict size $planned] $num $taps"
