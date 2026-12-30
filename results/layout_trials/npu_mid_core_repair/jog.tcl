# Add the 30 remaining through paths to the independent CTS copy.
set base $::env(MIDOUT)
read_db $base/bypass.odb
set db [ord::get_db_block];set tech [ord::get_db_tech]
set seven [$tech findLayer M7];set six [$tech findLayer M6];set via [$tech findVia VIA67]
if {$via eq "NULL" || [$db getName] ne "npu_mid_core" || [$seven getWidth]!=32 || [$six getWidth]!=32} {error "unexpected input"}
set yboxes {}
set rails [open $base/horiz.tsv w]
foreach supply {VDD VSS} {
    foreach wire [[$db findNet $supply] getSWires] {
        foreach b [$wire getWires] {
            if {[$b isVia] || [$b getTechLayer] ne $six} {continue}
            lappend yboxes [list [$b yMin] [$b yMax]]
            puts $rails [join [list $supply [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
        }
    }
}
close $rails
if {![llength $yboxes]} {error "missing M6 power"}
set f [open $base/jogs.tsv r];gets $f header
set added 0
while {[gets $f row]>=0} {
    lassign [split $row "\t"] name x x2 lo hi gap
    if {abs($x2-$x)<128 || $gap<72 || $lo%64!=16 || $hi%64!=16} {error "jog geometry $name"}
    foreach range $yboxes {
        lassign $range y1 y2
        foreach y [list $lo $hi] {
            if {max($y1-$y-16,$y-16-$y2)<72} {error "M6 power conflict $name $y $y1 $y2"}
        }
    }
    set n [$db findNet $name]
    if {$n eq "NULL" || [$n getWire] ne "NULL" || [llength [$n getITerms]] || [llength [$n getBTerms]]!=2} {error "unexpected feedthrough $name"}
    set e [odb::dbWireEncoder];$e begin [odb::dbWire_create $n]
    $e newPath $seven FIXED
    $e addPoint $x 42
    $e addPoint $x $lo
    $e addTechVia $via
    $e addPoint $x2 $lo
    $e addTechVia $via
    $e addPoint $x2 $hi
    $e addTechVia $via
    $e addPoint $x $hi
    $e addTechVia $via
    $e addPoint $x 134742
    $e end
    incr added
}
close $f
if {$added!=30} {error "missing jogs"}
set count 0
foreach net [$db getNets] {
    if {[$net getWire] eq "NULL"} {continue}
    if {![regexp {^by_i\[\d+\]$} [$net getName]]} {error "unexpected other routed net [$net getName]"}
    incr count
}
if {$count!=2048} {error "missing signal routes $count"}
set bad [check_placement -placeable -verbose]
if {$bad ne "" && $bad ne "0"} {error "placement failed"}
write_db $base/full.odb
puts "MID_FIXED routes=$count jogs=$added"
