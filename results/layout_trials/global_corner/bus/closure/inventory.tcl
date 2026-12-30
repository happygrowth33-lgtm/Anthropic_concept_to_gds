read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a" || [llength [$db getInsts]]!=64928 || [$db getDbUnitsPerMicron]!=1000} {error "unexpected GRT input"}
set dst $::env(EDGE_DEST)
proc bbox {box} {return [list [$box xMin] [$box yMin] [$box xMax] [$box yMax]]}
set h [open $dst/rows.tsv w]
foreach row [$db getRows] {
    set site [$row getSite]
    puts $h [join [list [$row getOrient] [$site getWidth] [$site getHeight] {*}[bbox [$row getBBox]]] "\t"]
}
close $h
set h [open $dst/masters.tsv w]
set seen {}
foreach inst [$db getInsts] {
    set master [$inst getMaster]
    set label [$master getName]
    if {[dict exists $seen $label]} {continue}
    dict set seen $label 1
    puts $h [join [list $label [$master getWidth] [$master getHeight] [$master isBlock]] "\t"]
}
close $h
set obj [[ord::get_db] findMaster BUFx2_ASAP7_75t_R]
puts "BUF [$obj getWidth] [$obj getHeight]"
foreach pin [$obj getMTerms] {
    if {[$pin getName] ni {A Y}} {continue}
    foreach mp [$pin getMPins] {
        foreach shape [$mp getGeometry] {
            puts "BUFFER_PIN [$pin getName] [[$shape getTechLayer] getName] [bbox $shape]"
        }
    }
}
set tags [open $dst/request.tsv r]
set f [open $dst/pins.tsv w]
puts $f "net\tinst\tcell\tpin\tdir\tx\ty\tx1\ty1\tx2\ty2"
set t [open $dst/trace.log w]
set names {}
while {[gets $tags row]>=0} {
    lassign [split $row "\t"] kind pin
    set i [string last / $pin]
    set name [string range $pin 0 [expr {$i-1}]]
    set port [string range $pin [expr {$i+1}] end]
    set inst [$db findInst $name]
    if {$inst eq "NULL"} {set inst [$db findInst [string map [list {[} {\[} {]} {\]}] $name]]}
    if {$inst eq "NULL"} {error "missing $name"}
    set net [[$inst findITerm $port] getNet]
    if {$net eq "NULL" || [$net getWire] ne "NULL"} {error "unusable $pin"}
    set key [$net getName]
    puts $t "TARGET $kind $pin $key"
    if {[dict exists $names $key]} {continue}
    dict set names $key 1
    foreach it [$net getITerms] {
        set mt [$it getMTerm]
        set cell [$it getInst]
        lassign [$it getAvgXY] ok x y
        if {!$ok} {error "unlocated $key $cell"}
        puts $f [join [list $key [$cell getName] [[$cell getMaster] getName] [$mt getName] [$mt getIoType] $x $y {*}[bbox [$it getBBox]]] "\t"]
    }
    foreach bt [$net getBTerms] {
        if {[llength [$bt getBPins]]!=1} {error "boundary $key"}
        set box [lindex [[lindex [$bt getBPins] 0] getBoxes] 0]
        set x [expr {([$box xMin]+[$box xMax])/2}]
        set y [expr {([$box yMin]+[$box yMax])/2}]
        puts $f [join [list $key PORT [[$box getTechLayer] getName] [$bt getName] PORT $x $y {*}[bbox $box]] "\t"]
    }
}
close $f
close $tags
close $t
set ::env(TARGETS) $dst/trace.log
set ::env(DUMP_TSV) $dst/guides.tsv
source [file join [file dirname [info script]] .. .. edge_dump.tcl]
check_placement -verbose
puts "INVENTORY_OK [dict size $names]"
