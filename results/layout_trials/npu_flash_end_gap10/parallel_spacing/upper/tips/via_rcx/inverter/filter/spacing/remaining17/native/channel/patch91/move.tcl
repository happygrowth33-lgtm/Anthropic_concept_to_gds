# Rebuild only the r_pl_data[90] bridge on a private copy of the verified R3 database.
read_db /tmp/r3.odb
set top [ord::get_db_block]
set tech [ord::get_db_tech]
set db [ord::get_db]
if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358761 ||
    [llength [$top getNets]]!=29430 || ![design_is_routed] || [$top getDbUnitsPerMicron]!=1000} {error "unexpected database"}
set net [$top findNet {r_pl_data[90]}]
if {$net eq "NULL"} {set net [$top findNet {r_pl_data\[90\]}]}
if {$net eq "NULL" || [$net getSigType] ne "SIGNAL" || [$net getWire] eq "NULL" ||
    [llength [$net getITerms]]!=1 || [llength [$net getBTerms]]!=1} {error "wrong terminals"}
puts "BRIDGE [$net getName]"
set y 1344656
set via [$tech findVia VIA56]
if {$via eq "NULL" || [[$tech findLayer M6] getPitch]!=64} {error "wrong technology"}
odb::dbWire_destroy [$net getWire]
set enc [odb::dbWireEncoder]
$enc begin [odb::dbWire_create $net]
$enc newPath [$tech findLayer M6] ROUTED
$enc addPoint 127596 $y
$enc addPoint 127692 $y
$enc newPath [$tech findLayer M5] ROUTED
$enc addPoint 127596 1344368 0
$enc addPoint 127596 $y
$enc newPath [$tech findLayer M5] ROUTED
$enc addPoint 127692 $y
$enc addPoint 127692 1346512 0
foreach x {127692 127596} {
    $enc newPath [$tech findLayer M5] ROUTED
    $enc addPoint $x $y
    $enc addTechVia $via
}
$enc end
if {![design_is_routed]} {error "incomplete routing"}
check_placement -verbose
set skip {}
foreach lib [$db getLibs] {
    foreach m [$lib getMasters] {
        if {[regexp {^(TAPCELL|DECAP|FILLER)} [$m getName]]} {lappend skip [$m getName]}
    }
}
write_verilog /work/6_final.v -remove_cells $skip
write_def /work/6_final.def
write_db /work/6_final.odb
puts "ROUTED [llength [$top getInsts]] [llength [$top getNets]]"
