# Replace one 1.188um decap per selected long horizontal wire by a buffer of equal area.
# Read only the checked M1 database. All trial files go to a different directory.
read_db /tmp/input/6_final.odb
set top [ord::get_db_block]
set db [ord::get_db]
set tech [ord::get_db_tech]
if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]]!=358662 || ![design_is_routed]} {error "unexpected block"}
set master [$db findMaster BUFx16f_ASAP7_75t_R]
if {[$master getWidth]!=1188 || [$master getHeight]!=270} {error "unexpected buffer size"}
foreach p {VDD VSS} {
    set supply($p) [$top findNet $p]
    if {$supply($p) eq "NULL"} {error "missing $p"}
}
set f [open /tmp/plan/wires.tsv]
while {[gets $f line]>=0} {
    set parts [split $line "\t"]
    lappend route([lindex $parts 0]) [lrange $parts 1 end]
}
close $f
proc trace_net {net items} {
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
    if {$v1!=2} {error "incorrect pin cuts"}
    $enc end
}
set f [open /tmp/plan/sites.txt]
set n 0
while {[gets $f line]>=0} {
    lassign $line label output name filler x y row track
    set net [$top findNet $label]
    set old [$top findInst $filler]
    if {$old eq "NULL" || $net eq "NULL" || [[$old getMaster] getName] ne "DECAPx10_ASAP7_75t_R" || [$old getLocation] ne [list $x $y]} {error "slot changed $line"}
    if {[$old getOrient] ne [expr {$row eq "FS" ? "MX" : "R0"}]} {error "row orientation changed $filler"}
    if {[[$old getMaster] getWidth]!=1188 || [[$old getMaster] getHeight]!=270} {error "incorrect decap footprint"}
    if {[$top findInst $name] ne "NULL" || [$top findNet $output] ne "NULL"} {error "name collision"}
    if {[llength [$net getITerms]]!=2 || [llength [$net getBTerms]] || [$net getSigType] ne "SIGNAL" || [$net getWire] eq "NULL"} {error "special wiring $label"}
    set launch NULL
    set capture NULL
    foreach p [$net getITerms] {
        set pin [$p getMTerm]
        switch [$pin getIoType] {
            INPUT  {set capture $p}
            OUTPUT {set launch $p}
            default {error "bidirectional signal"}
        }
    }
    if {$launch eq "NULL" || $capture eq "NULL"} {error "multi-driver"}
    set flow [list [[$launch getMTerm] getName] [[$capture getMTerm] getName]]
    if {$flow ni {{QN A} {Y D}}} {error "unexpected endpoints $flow"}
    if {[[[$launch getInst] getBBox] xMin]<$x+1188 || [[[$capture getInst] getBBox] xMax]>$x || $track<$y+38 || $track>$y+232} {error "wrong direction or track"}
    set stat [$old getPlacementStatus]
    odb::dbInst_destroy $old
    set inst [odb::dbInst_create $top $master $name]
    set orient [expr {$row eq "FS" ? "R180" : "MY"}]
    $inst setOrient $orient
    $inst setLocation $x $y
    $inst setPlacementStatus $stat
    if {[$inst getLocation] ne [list $x $y] || [$inst getOrient] ne $orient} {error "wrong location $name"}
    foreach p {VDD VSS} {
        [$inst findITerm $p] connect $supply($p)
        if {[[$inst findITerm $p] getNet] ne $supply($p)} {error "bad power $name"}
    }
    set new [odb::dbNet_create $top $output]
    $new setSigType SIGNAL
    $capture disconnect
    $capture connect $new
    [$inst findITerm A] connect $net
    [$inst findITerm Y] connect $new
    if {[$launch getNet] ne $net || [$capture getNet] ne $new || [llength [$net getITerms]]!=2 || [llength [$new getITerms]]!=2} {error "connection changed"}
    odb::dbWire_destroy [$net getWire]
    $net clearGuides
    trace_net $net $route($label)
    trace_net $new $route($output)
    incr n
    puts "STAGE_WEST $label $output $name $x $y $orient $track $flow"
}
close $f
if {2*$n!=[array size route] || $n<1 || [llength [$top getInsts]]!=358662 || ![design_is_routed]} {error "bad route result $n"}
check_placement -verbose
puts "WEST_PLACED 358662 $n"
set skip {}
foreach lib [$db getLibs] {
    foreach m [$lib getMasters] {
        if {[regexp {^(TAPCELL|DECAP|FILLER)} [$m getName]]} {lappend skip [$m getName]}
    }
}
write_verilog /work/6_final.v -remove_cells $skip
write_def /work/6_final.def
write_db /work/6_final.odb
puts "WEST_ROUTED $n"
