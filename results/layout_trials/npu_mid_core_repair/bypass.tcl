# Probe the aligned top/bottom M7 feedthrough pins on a clean CTS copy. Retain
# all power shapes, macro positions and fixed ports. Never write the run ODB.
read_db $::env(MIDODB)
set db [ord::get_db_block]
set tech [[ord::get_db] getTech]
set layer [$tech findLayer M7]
if {[$db getName] ne "npu_mid_core" || [$db getDbUnitsPerMicron]!=1000 || [$layer getWidth]!=32} {error "unexpected technology"}
set base $::env(MIDOUT)
set straps {};set rails [open $base/straps.tsv w]
foreach supply {VDD VSS} {
    foreach wire [[$db findNet $supply] getSWires] {
        foreach b [$wire getWires] {
            if {[$b isVia] || [$b getTechLayer] ne $layer} {continue}
            lappend straps [list [$b xMin] [$b xMax]]
            puts $rails [join [list $supply [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
        }
    }
}
close $rails
if {![llength $straps]} {error "power geometry missing"}
set other 0
foreach bterm [$db getBTerms] {
    if {[$bterm getSigType] in {POWER GROUND} || [regexp {^by_[io]\[\d+\]$} [$bterm getName]]} {continue}
    foreach pin [$bterm getBPins] {foreach box [$pin getBoxes] {
        if {[$box getTechLayer] eq $layer} {incr other}
    }}
}
set obstructions 0
foreach obs [$db getObstructions] {
    if {[[$obs getBBox] getTechLayer] eq $layer} {incr obstructions}
}
set macroObs 0
foreach i [$db getInsts] {
    if {![$i isBlock]} {continue}
    foreach box [[$i getMaster] getObstructions] {
        if {[$box getTechLayer] eq $layer} {incr macroObs}
    }
}
puts "M7_POWER [llength $straps] PORTS_OTHER $other OBS $obstructions MACRO_OBS $macroObs"
if {$other!=0 || $obstructions || $macroObs} {error "inspect other M7 geometry"}
set count 0;set conflicts 0;set occupied {};set routed 0
set positions [open $base/bypass.tsv w]
puts $positions "net\tx_nm\tfrom_nm\tto_nm\tpdn_gap_nm\tstatus"
for {set i 0} {$i<2048} {incr i} {
    set key [format {by_i[%d]} $i]
    set in [$db findBTerm $key];set out [$db findBTerm [format {by_o[%d]} $i]]
    if {$in eq "NULL" || $out eq "NULL"} {error "unmatched port $i"}
    set n [$in getNet]
    if {$n ne [$out getNet] || [$n getName] ne $key || [$n getSigType] ne "SIGNAL" || [llength [$n getITerms]] || [llength [$n getBTerms]]!=2 || [$n getWire] ne "NULL"} {error "unexpected topology $i"}
    set line {}
    foreach pin [list $in $out] {
        set bp [$pin getBPins]
        if {[llength $bp]!=1} {error "pin count"}
        set boxes [[lindex $bp 0] getBoxes]
        if {[llength $boxes]!=1} {error "shape count"}
        set b [lindex $boxes 0]
        if {[$b getTechLayer] ne $layer || [$b xMax]-[$b xMin]!=32} {error "bad track $i"}
        lappend line [expr {([$b xMin]+[$b xMax])/2}] [expr {([$b yMin]+[$b yMax])/2}]
    }
    lassign $line x y1 x2 y2
    if {$x!=$x2 || $x%64!=16 || $y1-$y2!=134700 || [dict exists $occupied $x]} {error "alignment $line"}
    dict set occupied $x 1
    set space 1000000
    foreach range $straps {
        lassign $range a b
        set space [expr {min($space,max($a-$x-16,$x-16-$b))}]
    }
    set ok [expr {$space>=72}]
    incr count
    if {!$ok} {incr conflicts} else {
        set wire [odb::dbWire_create $n]
        set enc [odb::dbWireEncoder]
        $enc begin $wire
        $enc newPath $layer FIXED
        $enc addPoint $x $y2
        $enc addPoint $x $y1
        $enc end
        incr routed
    }
    puts $positions [join [list $key $x $y2 $y1 $space [expr {$ok?"direct":"blocked"}]] "\t"]
}
close $positions
if {$count!=2048 || $routed+$conflicts!=2048} {error "missing bypass"}
puts "MID_STRAIGHT routed=$routed pdn_conflicts=$conflicts total=$count"
write_db $base/bypass.odb
puts "MID_BYPASS_SAVED"
