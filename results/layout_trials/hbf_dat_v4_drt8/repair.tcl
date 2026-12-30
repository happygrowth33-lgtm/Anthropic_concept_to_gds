read_db /tmp/original/5_2_route.odb
set top [ord::get_db_block]
set tech [ord::get_db_tech]
if {[$top getName] ne "hbf_dat" || [llength [$top getInsts]]!=100181 || [llength [$top getNets]]!=94825 || ![design_is_routed]} {error "wrong input"}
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
    if {$mode ne "replace" || $use ne "SIGNAL"} {error "unexpected route"}
    odb::dbWire_destroy [$net getWire]
    $enc begin [odb::dbWire_create $net]
    incr replaced
    foreach item $routes($raw) {
        lassign $item layer x y kind a b c d
        $enc newPath [$tech findLayer $layer] ROUTED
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
if {$clocks || $appended || $replaced==0 || $replaced!=[array size done]} {error "unexpected edits"}
puts "MODIFIED $replaced"
if {![design_is_routed]} {error "missing route"}
write_db /work/changed.odb
write_verilog /work/changed.v
write_def /work/changed.def
puts "SAVED $replaced ROUTED"
