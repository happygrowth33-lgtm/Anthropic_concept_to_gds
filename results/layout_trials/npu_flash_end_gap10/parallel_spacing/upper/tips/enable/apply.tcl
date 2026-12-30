# Stage an isolated 4-cell drive-strength check from the routed C3-U3 block.
read_db /tmp/input/6_final.odb
set top [ord::get_db_block]
set db [ord::get_db]
set f [open /work/plan.txt r]
set number 0
set extra 0
while {[gets $f line]>=0} {
    lassign $line name x y row neighbour cell width parts
    set buf [$top findInst $name]
    set phys [$top findInst $neighbour]
    if {[$buf getLocation] ne [list $x $y] || [[$buf getMaster] getName] ne "BUFx2_ASAP7_75t_R"} {error "buffer $name"}
    if {[$phys getLocation] ne [list [expr {$x+270}] $y] || [[$phys getMaster] getName] ne $cell || [[$phys getMaster] getWidth]!=$width || ![regexp {^(DECAP|FILLER)} $cell]} {error "right site $neighbour"}
    set orient [$buf getOrient]
    set stat [$phys getPlacementStatus]
    if {[$phys getOrient] ne $orient || ($row eq "N" && $orient ne "R0") || ($row eq "FS" && $orient ne "MX")} {error "orientation $name"}
    foreach p {A Y VDD VSS} {set prev($p) [[$buf findITerm $p] getNet]}
    foreach p {VDD VSS} {
        if {[$prev($p) getName] ne $p} {error "power $name"}
    }
    set master [$db findMaster BUFx4_ASAP7_75t_R]
    if {[$master getWidth]!=378 || [$master getHeight]!=270} {error "unexpected buffer"}
    odb::dbInst_destroy $phys
    $buf swapMaster $master
    if {[$buf getLocation] ne [list $x $y] || [$buf getOrient] ne $orient || [$buf getMaster] ne $master} {error "moved $name"}
    foreach p {A Y VDD VSS} {
        if {[[$buf findITerm $p] getNet] ne $prev($p)} {error "changed wiring $name $p"}
    }
    set pos [expr {$x+378}]
    if {$parts ne "-"} {
        foreach kind [split $parts ,] {
            if {![regexp {^(DECAP|FILLER)} $kind]} {error "non-filler"}
            set fill [$db findMaster ${kind}_ASAP7_75t_R]
            set label u3_ecofill_[incr extra]
            if {[$top findInst $label] ne "NULL" || [$fill getHeight]!=270} {error "filler $kind"}
            set repl [odb::dbInst_create $top $fill $label]
            $repl setOrient $orient
            $repl setLocation $pos $y
            $repl setPlacementStatus $stat
            foreach p {VDD VSS} {
                set terminal [$repl findITerm $p]
                $terminal connect $prev($p)
                if {[$terminal getNet] ne $prev($p)} {error "supply connection $label"}
            }
            if {[$repl getLocation] ne [list $pos $y]} {error "moved filler"}
            incr pos [$fill getWidth]
        }
    }
    if {$pos!=$x+270+$width} {error "changed footprint $name"}
    incr number
    puts "RESIZED $name $x $y [$prev(A) getName] [$prev(Y) getName] $neighbour $parts"
}
close $f
if {$number!=4 || $extra!=7 || [llength [$top getInsts]]!=358802 || ![design_is_routed]} {error "count or completion"}
check_placement -verbose
puts "DRIVE_PLACED 358802"
set skip {}
foreach lib [$db getLibs] {
    foreach m [$lib getMasters] {
        if {[regexp {^(TAPCELL|DECAP|FILLER)} [$m getName]]} {lappend skip [$m getName]}
    }
}
write_verilog /work/6_final.v -remove_cells $skip
write_def /work/6_final.def
write_db /work/6_final.odb
puts "DRIVE_ROUTED"
