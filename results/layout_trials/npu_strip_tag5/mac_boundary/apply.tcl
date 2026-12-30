# Derive an isolated five-bit physical interface from the eight-bit GRT block.
# The high input bits become internal nets. Leave the high output drivers intact.
read_db /tmp/db/5_1_grt.odb
set db [ord::get_db]
set tech [ord::get_db_tech]
set block [ord::get_db_block]
if {[$block getName] ne "mac_tile_fp4_core" || [$block getDbUnitsPerMicron]!=1000 ||
    [llength [$block getInsts]]!=56126 || [llength [$block getBTerms]]!=6703 ||
    [llength [$block getNets]]!=50251} {error "wrong MAC checkpoint"}
set tie [$db findMaster TIELOx1_ASAP7_75t_R]
if {[$tie getWidth]!=162 || [$tie getHeight]!=270} {error "unexpected TIELO master"}
set via [$tech findVia VIA12]
set m1 [$tech findLayer M1]
set m2 [$tech findLayer M2]
if {$via eq "NULL"} {error "missing VIA12"}

proc internalize {key direction driver pin} {
    global block
    set bt [$block findBTerm $key]
    set n [$bt getNet]
    if {[$n getName] ne $key || [$bt getIoType] ne $direction || [$n getSigType] ne "SIGNAL" ||
        [llength [$n getBTerms]]!=1 || [llength [$n getITerms]]!=1 ||
        ![llength [$n getGuides]] || [$n getWire] ne "NULL"} {error "unexpected connectivity on $key"}
    set it [lindex [$n getITerms] 0]
    set inst [$it getInst]
    if {[$inst getName] ne $driver || [[$inst getMaster] getName] ne "AO21x1_ASAP7_75t_R" ||
        [[$it getMTerm] getName] ne $pin} {error "unexpected cell on $key"}
    puts "REMOVED_PORT $key $direction [$inst getName] $pin [llength [$n getGuides]]"
    $n clearGuides
    odb::dbBTerm_destroy $bt
    if {[llength [$n getBTerms]]!=0 || [llength [$n getGuides]]!=0 || [$it getNet] ne $n} {error "detach $key"}
    if {![regexp {^([a-z_]+)\[([567])\]$} $key all bus bit]} {error "unsafe name $key"}
    set internal [format {mac_hidden_%s_%d} $bus $bit]
    if {[$block findNet $internal] ne "NULL" || ![$n rename $internal]} {error "rename $key"}
    return $n
}

foreach {k sink driver x y orient dx dy} {
    5 _31281_ _31118_ 1296 2990790 MX  648 117
    6 _31278_ _31112_ 1890 2990790 MX 1566 117
    7 _49815_ _49744_ 2700 2991060 R0 3294 153
} {
    set dest [$block findInst $sink]
    if {[$dest getLocation] ne [list $dx $y] || [$dest getOrient] ne $orient} {error "moved receiver $sink"}
    set n [internalize [format {seg_tag[%d]} $k] INPUT $sink A1]
    internalize [format {y_tag[%d]} $k] OUTPUT $driver Y
    set inst [odb::dbInst_create $block $tie mac_tag_tie_$k]
    $inst setOrient $orient
    $inst setLocation $x $y
    $inst setPlacementStatus LOCKED
    foreach key {VDD VSS} {
        set supply [$block findNet $key]
        [$inst findITerm $key] connect $supply
        [$inst findITerm $key] setSpecial
        if {![$supply isSpecial] || ![[$inst findITerm $key] isSpecial]} {error "supply $key"}
    }
    [$inst findITerm L] connect $n
    # One on-track M2 wire and a VIA12 at each signal pin. Preserve this
    # short local connection through later detailed routing as fixed metal.
    set a [expr {$x+135}]
    set b [expr {$dx+27}]
    set t [expr {$y+$dy}]
    if {($t%270) ni {45 81 117 153 189 225}} {error "off track"}
    set w [odb::dbWire_create $n]
    set enc [odb::dbWireEncoder]
    $enc begin $w
    $enc newPath $m2 FIXED
    $enc addPoint $a $t
    $enc addPoint $b $t
    foreach px [list $a $b] {
        $enc newPath $m1 FIXED
        $enc addPoint $px $t
        $enc addTechVia $via
    }
    $enc end
    puts "TAG_TIE $k $x $y $orient $a $b $t"
}
if {[llength [$block getInsts]]!=56129 || [llength [$block getBTerms]]!=6697 ||
    [llength [$block getNets]]!=50251} {error "wrong totals after boundary change"}
write_db /tmp/mac/tag5.odb
# Reopen the saved database in a new OpenROAD session before exporting Verilog.
puts "SAVED_MAC5 56129 6697 50251"
