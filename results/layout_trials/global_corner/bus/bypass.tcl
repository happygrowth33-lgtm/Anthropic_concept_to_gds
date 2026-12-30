# Change a private ODB only. Expect exactly a single non-inverting path per SRAM input.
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
set start [llength [$db getInsts]]
set count [llength [$db getNets]]
set removed 0
set cuts 0
set visited {}
set freed {}
set guide_count 0
set limit [open $dst/cuts.tsv r]
write_verilog -sort -include_pwr_gnd $dst/before.v
while {[gets $limit line]>=0} {
    lassign [split $line "\t"] bit leader driver target bufstr netstr
    set cells [split $bufstr ","]
    set wires [split $netstr ","]
    if {![llength $cells] || [llength $cells]!=[llength $wires]} {error "invalid cut $bit"}
    set lead [$db findNet $leader]
    set source [[$db findInst $driver] findITerm Y]
    set sink [[$db findInst $target] findITerm A]
    if {[$source getNet] ne $lead} {error "wrong source $leader"}
    set previous $source
    set n $lead
    set endpoints {}
    set delete {}
    set drop {}
    foreach inst $cells name $wires {
        set cell [$db findInst $inst]
        if {[$cell isFixed] || [[$cell getMaster] getName] ne "BUFx2_ASAP7_75t_R" || ![regexp {^hold\d+$} $inst]} {error "not a hold buffer $inst"}
        set a [$cell findITerm A]
        set y [$cell findITerm Y]
        if {[$a getNet] ne $n || ![regexp {^net\d+$} $name] || [[$y getNet] getName] ne $name} {error "chain mismatch $inst"}
        foreach it [$cell getITerms] {
            if {$it ne $a && $it ne $y && [[$it getMTerm] getSigType] ni {POWER GROUND}} {error "another pin $inst"}
        }
        lappend delete $cell
        set n [$y getNet]
        lappend drop $n
    }
    if {[$sink getNet] ne $n} {error "wrong destination $target"}
    foreach net [linsert $drop 0 $lead] {
        set name [$net getName]
        if {[dict exists $visited $name] || [$net getWire] ne "NULL" || [llength [$net getITerms]]!=2 || [llength [$net getBTerms]] || [$net getSigType] ne "SIGNAL"} {error "uncuttable $name"}
        dict set visited $name 1
        set got {}
        foreach g [$net getGuides] {
            set b [$g getBox]
            set row [list [[$g getLayer] getName] [[$g getViaLayer] getName] [$g isConnectedToTerm] [$g isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]]
            if {[$g isConnectedToTerm] && ($net eq $lead || $net eq $n)} {dict set endpoints $row 1}
            lappend got $row
        }
        if {[lsort $got] ne [lsort [dict get $baseline $name]]} {error "guide mismatch $name"}
    }
    $sink disconnect
    $sink connect $lead
    foreach cell $delete {
        dict set freed [$cell getName] 1
        odb::dbInst_destroy $cell
        incr removed
    }
    foreach net $drop {
        if {[llength [$net getITerms]] || [llength [$net getBTerms]]} {error "other loads"}
        odb::dbNet_destroy $net
    }
    $lead clearGuides
    set taps 0
    foreach row [dict get $planned $leader] {
        lassign $row a b t c x y u v
        if {$c!=0 || ($t && ![dict exists $endpoints $row])} {error "invalid access $bit"}
        set g [odb::dbGuide_create $lead $layer($a) $layer($b) [odb::new_Rect $x $y $u $v] $c]
        if {$g eq "NULL"} {error "guide creation $name"}
        $g setIsConnectedToTerm $t
        incr taps $t
        incr guide_count
    }
    if {$taps!=2 || [llength [$lead getITerms]]!=2 || [$source getNet] ne $lead || [$sink getNet] ne $lead} {error "connectivity $bit"}
    incr cuts
}
close $limit
if {$cuts!=[dict size $planned] || [dict size $baseline]!=[dict size $visited] || $removed!=[dict size $freed] || $start-[llength [$db getInsts]]!=$removed || $count-[llength [$db getNets]]!=$removed} {error "accounting"}
puts "BUS_ECO $cuts $removed $guide_count"
check_placement -verbose
puts "BUS_DPL_OK"
write_db $dst/short.odb
puts "BUS_SAVED"
