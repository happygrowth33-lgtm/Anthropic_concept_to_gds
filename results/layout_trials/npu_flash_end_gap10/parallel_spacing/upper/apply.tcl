# Run from a clean, writable directory with ops.tsv and a read-only /tmp/input.
set pilot [info exists ::env(ROUTE_PILOT)]
if {$pilot} {
    read_lef /OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7_tech_1x_201209.lef
    read_def /work/original.def
} else {
    read_db /tmp/input/6_final.odb
}
set top [ord::get_db_block]
set tech [ord::get_db_tech]
set db [ord::get_db]
if {!$pilot && ([$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358799 ||
    [llength [$top getNets]]!=29430 || ![design_is_routed])} {error "unexpected block"}
if {[$top getDbUnitsPerMicron]!=1000} {error "wrong DBU"}
set fh [open /work/ops.tsv r]
while {[gets $fh line]>=0} {
    set entry [split $line "\t"]
    if {[llength $entry]!=12} {error "invalid operation"}
    lassign $entry raw key use action
    if {![info exists routes($raw)]} {
        set params($raw) [list $key $use $action]
    }
    if {$params($raw) ne [list $key $use $action]} {error "conflicting names or actions"}
    lappend routes($raw) [lrange $entry 4 end]
}
close $fh
set clocks 0
set replaced 0
set appended 0
set enc [odb::dbWireEncoder]
foreach raw [array names routes] {
    lassign $params($raw) key use mode
    set net [$top findNet $raw]
    if {$net eq "NULL"} {set net [$top findNet $key]}
    if {$net eq "NULL" || [$net getSigType] ne $use || [$net getWire] eq "NULL" ||
        [info exists done([$net getId])]} {error "wire lookup failed $raw $key $use"}
    set done([$net getId]) 1
    if {$use eq "CLOCK"} {incr clocks}
    if {$mode eq "append"} {
        $enc append [$net getWire]
        incr appended
    } elseif {$mode eq "replace"} {
        odb::dbWire_destroy [$net getWire]
        $enc begin [odb::dbWire_create $net]
        incr replaced
    } else {error "unknown action"}
    foreach item $routes($raw) {
        lassign $item layer x y kind a b c d
        $enc newPath [$tech findLayer $layer] ROUTED
        if {$mode eq "append" && $kind ne "patch"} {error "unexpected primitive"}
        switch $kind {
            wire {
                if {$c eq ""} {$enc addPoint $x $y} else {$enc addPoint $x $y $c}
                if {$d eq ""} {$enc addPoint $a $b} else {$enc addPoint $a $b $d}
            }
            via {
                set via [$tech findVia $a]
                if {$via eq "NULL"} {error "missing $a"}
                $enc addPoint $x $y
                $enc addTechVia $via
            }
            patch {
                $enc addPoint $x $y
                $enc addRect $a $b $c $d
            }
            default {error "unsupported route type $kind"}
        }
    }
    $enc end
}
if {$clocks!=0 || $appended!=2445 || $replaced!=0 || [array size done]!=2445} {error "unexpected edits"}
puts "EDITED [array size done] CLOCKS $clocks APPEND $appended REPLAY $replaced"
if {!$pilot} {
    if {![design_is_routed] || [llength [$top getNets]]!=29430} {error "routing incomplete"}
    set skip {}
    foreach lib [$db getLibs] {
        foreach m [$lib getMasters] {
            if {[regexp {^(TAPCELL|DECAP|FILLER)} [$m getName]]} {lappend skip [$m getName]}
        }
    }
    write_verilog /work/6_final.v -remove_cells $skip
    puts "ROUTED [llength [$top getInsts]] [llength [$top getNets]]"
}
write_def /work/6_final.def
write_db /work/6_final.odb
puts "EXPORTED $pilot"
