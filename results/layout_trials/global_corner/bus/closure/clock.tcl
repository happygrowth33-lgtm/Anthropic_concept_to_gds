# Replace only the guide lists on the chosen nets after confirming every original.
read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "wrong design"}
set dst $::env(EDGE_DEST)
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
    if {$name eq "clknet_1_0_0_clk_regs"} {
        set pins {}
        foreach term [$net getITerms] {lappend pins "[[$term getInst] getName]/[[$term getMTerm] getName]"}
        if {[lsort $pins] ne {clkbuf_1_0_0_clk_regs/Y clkbuf_3_0_0_clk_regs/A clkbuf_3_1_0_clk_regs/A clkbuf_3_2_0_clk_regs/A clkbuf_3_3_0_clk_regs/A}} {error "clock changed"}
    } elseif {[$net getSigType] ne "SIGNAL" || $name ni {net41067 net41096 net41127 net41144} || [llength [$net getITerms]] ni {2 3}} {error "not a nominated signal $name"}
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
    if {[llength $to] ni {2 3 5} || [lsort $from] ne [lsort $to]} {error "terminal mismatch $name"}
}
check_placement -verbose
puts "BUS_DPL_OK"
write_db $dst/short.odb
puts "BUS_APPLIED [dict size $planned] $num $taps"
