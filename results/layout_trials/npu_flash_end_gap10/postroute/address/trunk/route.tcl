# Replay the capture plan on a private copy. Split one buffer on the shared
# CSR/adapter branch. The original outer terminals and 1.620 um slot stay put.
read_db /tmp/original/6_final.odb
set file [open /tmp/code/clock/review.tcl r]
set script [read $file]
close $file
set cut [string first {set fh [open /tmp/window.tcl r]} $script]
if {$cut<1} {error "missing clock procedure"}
eval [string range $script 0 [expr {$cut-1}]]
clock_trial
set db [ord::get_db]
set top [ord::get_db_block]
set tech [ord::get_db_tech]
set via [$tech findVia VIA12]
set old [$top findInst cp_b7]
if {[[$old getMaster] getName] ne "BUFx24_ASAP7_75t_R" || [$old getLocation] ne "2592 1192050" || [$old getOrient] ne "R0"} {error "unexpected cp_b7"}
set status [$old getPlacementStatus]
proc netpins {net} {
    set pins {}
    foreach t [$net getITerms] {lappend pins "[[$t getInst] getName]/[[$t getMTerm] getName]"}
    if {[llength [$net getBTerms]]} {error "unexpected external terminal"}
    return [lsort $pins]
}
set input [[$old findITerm A] getNet]
set output [[$old findITerm Y] getNet]
if {[$input getName] ne "cp_b6_n" || [netpins $input] ne "cp_b6/Y cp_b7/A cp_t_link/A"} {error "input branch mismatch"}
if {[$output getName] ne "cp_b7_n" || [netpins $output] ne "cp_b7/Y cp_t_adapter/A cp_t_csr/A"} {error "output branch mismatch"}
foreach p {VDD VSS} {
    set supply($p) [[$old findITerm $p] getNet]
    if {[$supply($p) getName] ne $p} {error "supply mismatch"}
}
set stages [list BUFx4f HB3xp67 BUFx12]
set pos 2592
set chain {}
foreach typ $stages name {cp_b7 cp_b7_delay cp_b7_drive} width {432 324 864} {
    set master [$db findMaster $typ\_ASAP7_75t_R]
    if {$master eq "NULL" || [$master getWidth]!=$width || [$master getHeight]!=270} {error "incorrect size $typ"}
    if {$name eq "cp_b7"} {
        set inst $old
        $inst swapMaster $master
        [$inst findITerm Y] disconnect
    } else {
        if {[$top findInst $name] ne "NULL"} {error "duplicate cell"}
        set inst [odb::dbInst_create $top $master $name]
        foreach p {VDD VSS} {[$inst findITerm $p] connect $supply($p)}
    }
    $inst setOrient R0
    $inst setLocation $pos 1192050
    $inst setPlacementStatus $status
    foreach p {VDD VSS} {
        if {[[$inst findITerm $p] getNet] ne $supply($p)} {error "supply mismatch $name"}
    }
    if {[$inst getMaster] ne $master || [$inst getLocation] ne [list $pos 1192050]} {error "position $name"}
    puts "TRUNK_CELL $name $typ $pos 1192050 $width"
    incr pos $width
    lappend chain $inst
}
if {$pos!=4212} {error "incorrect end of slot"}
[[lindex $chain 2] findITerm Y] connect $output
if {[netpins $input] ne "cp_b6/Y cp_b7/A cp_t_link/A" || [netpins $output] ne "cp_b7_drive/Y cp_t_adapter/A cp_t_csr/A"} {error "wrong outer taps"}
foreach n {0 1} x1 {2997 3321} x2 {3051 3375} y {1192167 1192203} {
    set name cp_b7_local_$n
    if {[$top findNet $name] ne "NULL"} {error "duplicate net"}
    set net [odb::dbNet_create $top $name]
    $net setSigType CLOCK
    [[lindex $chain $n] findITerm Y] connect $net
    [[lindex $chain [expr {$n+1}]] findITerm A] connect $net
    set wire [odb::dbWire_create $net]
    set enc [odb::dbWireEncoder]
    $enc begin $wire
    foreach x [list $x1 $x2] {
        $enc newPath [$tech findLayer M1] ROUTED
        $enc addPoint $x $y
        $enc addTechVia $via
    }
    $enc newPath [$tech findLayer M2] ROUTED
    $enc addPoint $x1 $y
    $enc addPoint $x2 $y
    $enc end
    puts "TRUNK_WIRE $name [netpins $net] $x1 $y $x2 $y"
}
if {![design_is_routed] || [llength [$top getInsts]]!=358597} {error "routing or count"}
check_placement -verbose
puts "TRUNK_PLACED 358597"
set skip {}
foreach lib [$db getLibs] {
    foreach m [$lib getMasters] {
        if {[regexp {^(TAPCELL|DECAP|FILLER)} [$m getName]]} {lappend skip [$m getName]}
    }
}
write_verilog /work/6_final.v -remove_cells $skip
write_def /work/6_final.def
write_db /work/6_final.odb
puts "TRUNK_ROUTED"
