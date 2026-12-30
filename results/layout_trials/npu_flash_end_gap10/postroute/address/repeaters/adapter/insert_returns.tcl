# Add a delay cell on one adapter to link signal in a scratch database.
read_db /tmp/input/6_final.odb
set top [ord::get_db_block]
set db [ord::get_db]
set tech [ord::get_db_tech]
if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358797 || ![design_is_routed]} {error "unexpected block"}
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
set del [$db findMaster HB1xp67_ASAP7_75t_R]
set small [$db findMaster DECAPx1_ASAP7_75t_R]
set big [$db findMaster DECAPx6_ASAP7_75t_R]
foreach m [list $del $small $big] w {216 216 756} {
    if {[$m getWidth]!=$w || [$m getHeight]!=270} {error "wrong replacement dimensions"}
}
foreach p {VDD VSS} {set supply($p) [$b findNet $p]}
set fh [open /tmp/plan/sites.txt]
set changed 0
while {[gets $fh line]>=0} {
    lassign $line label name filler x y ori launch load offset
    lassign [split $launch /] driver driverpin
    set origin [$b findInst $driver]
    if {$origin eq "NULL"} {error "missing $driver"}
    set upstream [$origin findITerm $driverpin]
    if {$upstream eq "NULL"} {error "missing $launch"}
    set net [$upstream getNet]
    if {$net eq "NULL"} {error "bad signal $label"}
    if {[string map [list {\[} {[} {\]} {]}] [$net getName]] ne $label} {error "wrong driver $launch"}
    if {[$net getWire] eq "NULL" || [$net getSigType] ne "SIGNAL" || [llength [$net getITerms]]!=2 || [llength [$net getBTerms]]} {error "expected point-to-point signal $label"}
    set src NULL
    set dst NULL
    foreach term [$net getITerms] {
        set pin [$term getMTerm]
        set cell [$term getInst]
        set instname [string map [list {\[} {[} {\]} {]}] [$cell getName]]
        set key "$instname/[$pin getName]"
        if {$key eq $launch && [$pin getIoType] eq "OUTPUT"} {
            set src $term
        } elseif {$key eq $load && [$pin getIoType] eq "INPUT"} {
            set dst $term
        } else {error "unexpected $key on $label, expected $launch to $load"}
    }
    if {$src eq "NULL" || $dst eq "NULL" || $launch ne {u_adapter/pl_data[1469]} || $load ne {u_link/pl_data[1469]}} {error "wrong endpoints"}
    if {$offset==756} {
        set capL $big
        set capR $small
    } elseif {$offset==216} {
        set capL $small
        set capR $big
    } else {error "invalid offset"}
    set old [$b findInst $filler]
    set rot [expr {$ori eq "FS" ? "MX" : "R0"}]
    if {$old eq "NULL" || [[$old getMaster] getName] ne "DECAPx10_ASAP7_75t_R" || [$old getLocation] ne [list $x $y] || [$old getOrient] ne $rot} {error "slot changed $filler"}
    if {[[$old getMaster] getWidth]!=1188 || [[$old getMaster] getHeight]!=270} {error "bad slot dimensions"}
    set status [$old getPlacementStatus]
    foreach term [$old getITerms] {
        if {[[$term getMTerm] getSigType] ni {POWER GROUND}} {error "active load on decap"}
    }
    odb::dbInst_destroy $old
    set off 0
    foreach tag {l a r} master [list $capL $del $capR] {
        set key "$name$tag"
        if {[$b findInst $key] ne "NULL"} {error "duplicate cell name"}
        set inst [odb::dbInst_create $b $master $key]
        $inst setOrient $rot
        set xx [expr {$x+$off}]
        $inst setLocation $xx $y
        $inst setPlacementStatus $status
        if {[$inst getLocation] ne [list $xx $y] || [$inst getOrient] ne $rot} {error "cell moved"}
        foreach p {VDD VSS} {
            [$inst findITerm $p] connect $supply($p)
            if {[[$inst findITerm $p] getNet] ne $supply($p)} {error "bad rail $key"}
        }
        incr off [$master getWidth]
        set c($tag) $inst
    }
    if {$off!=1188} {error "slot dimensions changed"}
    foreach part {sink} {
        set q [format "%s_%s" $name $part]
        if {[$b findNet $q] ne "NULL"} {error "duplicate net $q"}
        set n($part) [odb::dbNet_create $b $q]
        $n($part) setSigType SIGNAL
    }
    set n(source) $net
    $dst disconnect
    $dst connect $n(sink)
    [$c(a) findITerm A] connect $net
    [$c(a) findITerm Y] connect $n(sink)
    if {[$src getNet] ne $net || [$dst getNet] ne $n(sink)} {error "lost terminal"}
    odb::dbWire_destroy [$net getWire]
    foreach part {source sink} k {1 1} {
        if {[llength [$n($part) getITerms]]!=2} {error "terminal count"}
        set q [format "%s_%s" $name $part]
        trace_net $n($part) $route($q) $k
    }
    incr changed
    puts "CHAIN_ROUTE $label $name $x $y"
}
close $fh
if {$changed!=1 || [array size route]!=2 || [llength [$b getInsts]]!=358799 || [llength [$b getNets]]!=29430 || ![design_is_routed]} {error "unrouted or incomplete"}
check_placement -verbose
puts "CHAIN_PLACED 358799 $changed"
set skip {}
foreach lib [$db getLibs] {
    foreach m [$lib getMasters] {
        if {[regexp {^(TAPCELL|DECAP|FILLER)} [$m getName]]} {lappend skip [$m getName]}
    }
}
write_verilog /work/6_final.v -remove_cells $skip
write_def /work/6_final.def
write_db /work/6_final.odb
puts "CHAIN_ROUTED $changed"
