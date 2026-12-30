# Rewire the Y access of 25 same-footprint delay cells on an isolated copy.
read_db /tmp/input/6_final.odb
set top [ord::get_db_block]
set db [ord::get_db]
set tech [ord::get_db_tech]
if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358662 || ![design_is_routed]} {error "unexpected block"}
set f [open /tmp/plan/wires.tsv]
while {[gets $f line]>=0} {
    set parts [split $line "\t"]
    lappend route([lindex $parts 0]) [lrange $parts 1 end]
}
close $f
proc trace_net {net items cuts} {
    global tech
    set w [odb::dbWire_create $net]
    set enc [odb::dbWireEncoder]
    $enc begin $w
    set v1 0
    foreach item $items {
        lassign $item m x y act a b c d
        $enc newPath [$tech findLayer $m] ROUTED
        if {$act eq "wire"} {
            if {$c eq ""} {$enc addPoint $x $y} else {$enc addPoint $x $y $c}
            if {$d eq ""} {$enc addPoint $a $b} else {$enc addPoint $a $b $d}
        } elseif {$act eq "via"} {
            $enc addPoint $x $y
            set via [$tech findVia $a]
            if {$via eq "NULL"} {error "missing $a"}
            $enc addTechVia $via
            if {$a eq "VIA12"} {incr v1}
        } elseif {$act eq "patch"} {
            $enc addPoint $x $y
            $enc addRect $a $b $c $d
        } else {error "unknown wire primitive $item"}
    }
    if {$v1!=$cuts} {error "incorrect pin cuts"}
    $enc end
}
set b $top
set cuts [dict create net2574 1 net2915 1 net2911 1 net3026 1 net2917 1 net2943 1 net2941 1 net2963 1 net2952 1 net2946 1 net2947 1 net2953 1 net2311 2 net3008 1 net2545 1 net3286 1 net2984 1 net3023 1 net3011 1 net3027 1 net3001 1 net2989 1 net2929 1 net2549 2 net1942 2]
    set fh [open /tmp/plan/sites.txt r]
    set changed 0
    while {[gets $fh line]>=0} {
        lassign $line name orig next x y
        if {$orig ne "BUFx2_ASAP7_75t_R" || $next ne "HB2xp67_ASAP7_75t_R"} {error "unexpected masters"}
        set inst [$b findInst $name]
        set m [$inst getMaster]
        set target [$db findMaster $next]
        if {[$m getName] ne $orig || [$inst getLocation] ne [list $x $y]} {error "unexpected $name"}
        if {[$m getWidth]!=[$target getWidth] || [$m getHeight]!=[$target getHeight]} {error "footprint changed"}
        set orient [$inst getOrient]
        foreach p {A Y VDD VSS} {set before($p) [[[$inst findITerm $p] getNet] getName]}
        $inst swapMaster $target
        if {[$inst getMaster] ne $target || [$inst getLocation] ne [list $x $y] || [$inst getOrient] ne $orient} {error "moved $name"}
        foreach p {A Y VDD VSS} {
            if {[[[$inst findITerm $p] getNet] getName] ne $before($p)} {error "$name changed wiring"}
        }
        set label $before(Y)
        if {![info exists route($label)] || [info exists done($label)]} {error "wrong output $label"}
        set net [$top findNet $label]
        set prior [$net getWire]
        if {$prior eq "NULL" || [$net getSigType] ne "SIGNAL"} {error "bad source $label"}
        odb::dbWire_destroy $prior
        trace_net $net $route($label) [dict get $cuts $label]
        set done($label) 1
        puts "HOLD_SWAP $name $label $x $y"
        incr changed
    }
    close $fh
if {$changed!=25 || [array size route]!=25 || [llength [$b getInsts]]!=358662 || ![design_is_routed]} {error "incomplete rewire"}
check_placement -verbose
puts "HOLD_PLACED 358662 $changed"
set skip {}
foreach lib [$db getLibs] {
    foreach m [$lib getMasters] {
        if {[regexp {^(TAPCELL|DECAP|FILLER)} [$m getName]]} {lappend skip [$m getName]}
    }
}
write_verilog /work/6_final.v -remove_cells $skip
write_def /work/6_final.def
write_db /work/6_final.odb
puts "HOLD_ROUTED $changed"
