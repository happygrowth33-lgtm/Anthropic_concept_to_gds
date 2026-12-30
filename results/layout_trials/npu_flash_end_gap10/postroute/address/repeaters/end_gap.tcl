# Shift two local M2 output stubs. No changes to instances, clocks or ports.
read_db /tmp/input/6_final.odb
set top [ord::get_db_block]
set tech [ord::get_db_tech]
if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358662 || ![design_is_routed]} {error "unexpected block"}
set stream [open /tmp/plan/wires.tsv]
set routes {}
while {[gets $stream line]>=0} {
    set row [split $line "\t"]
    if {[lindex $row 0] ni {upper_015_n upper_004_n}} {error "unexpected change"}
    dict lappend routes [lindex $row 0] [lrange $row 1 end]
}
close $stream
foreach {buf x y count from to} {upper_015 337770 35370 11 35415 35487 upper_004 466074 58050 15 58203 58239} {
    set inst [$top findInst $buf]
    set name ${buf}_n
    set net [$top findNet $name]
    if {[$inst getLocation] ne [list $x $y] || [$inst getOrient] ne "MY" || [[$inst getMaster] getName] ne "BUFx16f_ASAP7_75t_R"} {error "wrong buffer"}
    if {[llength [$net getITerms]]!=2 || [llength [$net getBTerms]] || [$net getSigType] ne "SIGNAL"} {error "unexpected net"}
    if {[[[$inst findITerm Y] getNet] getName] ne $name} {error "wrong connection"}
    set ops [dict get $routes $name]
    if {[llength $ops]!=$count} {error "wrong route size"}
    odb::dbWire_destroy [$net getWire]
    set enc [odb::dbWireEncoder]
    $enc begin [odb::dbWire_create $net]
    foreach op $ops {
        lassign $op m x y action a b c d
        $enc newPath [$tech findLayer $m] ROUTED
        if {$action eq "wire"} {
            if {$c ne "" || $d ne ""} {error "unexpected endpoint extension"}
            $enc addPoint $x $y
            $enc addPoint $a $b
        } elseif {$action eq "via"} {
            $enc addPoint $x $y
            $enc addTechVia [$tech findVia $a]
        } elseif {$action eq "patch"} {
            $enc addPoint $x $y
            $enc addRect $a $b $c $d
        } else {error "unknown action"}
    }
    $enc end
    puts "OUTPUT_SHIFT $name $from $to"
}
if {![design_is_routed]} {error "incomplete route"}
write_def /work/6_final.def
write_db /work/6_final.odb
