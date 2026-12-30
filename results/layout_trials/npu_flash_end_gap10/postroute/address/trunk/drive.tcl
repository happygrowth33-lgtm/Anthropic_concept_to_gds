# Private copy only. Test nine delay cells and one-site expansion of 66 output inverters.
read_db /tmp/original/6_final.odb
set f [open /tmp/code/trunk/hold_screen.tcl]
set body [read $f]
close $f
set cut [string first {set fh [open /tmp/window.tcl r]} $body]
if {$cut<1} {error "missing delay selection"}
eval [string range $body 0 [expr {$cut-1}]]
return_delay_test
set top [ord::get_db_block]
set db [ord::get_db]
set f [open /tmp/code/measured/trunk/drive_plan.txt r]
set number 0
set extra 0
while {[gets $f line]>=0} {
    lassign $line name x y row neighbour cell width parts
    set inv [$top findInst $name]
    set phys [$top findInst $neighbour]
    if {[$inv getLocation] ne [list $x $y] || [[$inv getMaster] getName] ne "INVx1_ASAP7_75t_R"} {error "inverter $name"}
    if {[$phys getLocation] ne [list [expr {$x+162}] $y] || [[$phys getMaster] getName] ne $cell || [[$phys getMaster] getWidth]!=$width || ![regexp {^(DECAP|FILLER)} $cell]} {error "right site $neighbour"}
    set orient [$inv getOrient]
    set stat [$phys getPlacementStatus]
    if {[$phys getOrient] ne $orient || ($row eq "N" && $orient ne "R0") || ($row eq "FS" && $orient ne "MX")} {error "orientation $name"}
    foreach p {A Y VDD VSS} {set prev($p) [[$inv findITerm $p] getNet]}
    foreach p {VDD VSS} {
        if {[$prev($p) getName] ne $p} {error "power $name"}
    }
    set master [$db findMaster INVx2_ASAP7_75t_R]
    if {[$master getWidth]!=216 || [$master getHeight]!=270} {error "unexpected inverter"}
    odb::dbInst_destroy $phys
    $inv swapMaster $master
    if {[$inv getLocation] ne [list $x $y] || [$inv getOrient] ne $orient || [$inv getMaster] ne $master} {error "moved $name"}
    foreach p {A Y VDD VSS} {
        if {[[$inv findITerm $p] getNet] ne $prev($p)} {error "changed wiring $name $p"}
    }
    set pos [expr {$x+216}]
    if {$parts ne "-"} {
        foreach kind [split $parts ,] {
            if {![regexp {^(DECAP|FILLER)} $kind]} {error "non-filler"}
            set fill [$db findMaster ${kind}_ASAP7_75t_R]
            set label drive_fill_[incr extra]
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
    if {$pos!=$x+162+$width} {error "changed footprint $name"}
    incr number
    puts "RESIZED $name $x $y [$prev(A) getName] [$prev(Y) getName] $neighbour $parts"
}
close $f
if {$number!=66 || $extra!=131 || [llength [$top getInsts]]!=358662 || ![design_is_routed]} {error "count or completion"}
check_placement -verbose
puts "DRIVE_PLACED 358662"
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
