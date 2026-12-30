# Bare placement study on the final routed database after remove_fillers. Do not write a replacement GDS.
set lib /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
source /OpenROAD-flow-scripts/flow/platforms/asap7/liberty_suppressions.tcl
foreach path [list {*}[glob ${lib}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${lib}_INVBUF_RVT_TT_nldm_220122.lib.gz ${lib}_SEQ_RVT_TT_nldm_220123.lib] {read_liberty $path}
read_liberty /rams/ram2p_1024x72_TT.lib
read_db /tmp/in/6_final.odb
remove_fillers
set db [ord::get_db_block]
set orig [llength [$db getInsts]]
if {[$db getName] ne "npu_act_seg" || [$db getDbUnitsPerMicron]!=1000} {error "wrong block"}
set master BUFx6f_ASAP7_75t_R
set buf [[ord::get_db] findMaster $master]
if {[$buf getWidth]!=540 || [$buf getHeight]!=270} {error "incorrect buffer geometry"}
set f [open /tmp/diag/measured/repeaters.tsv r]
set used {};set N 0;set pairs {}
while {[gets $f row]>=0} {
    lassign [split $row "\t"] driver pin netname filler fm x y orient
    set src [$db findInst $driver]; set net [$db findNet $netname]
    if {$src eq "NULL" || $net eq "NULL" || [$net getSigType] ne "SIGNAL"} {error "wrong signal $driver $netname"}
    if {[dict exists $used $filler] || [$db findInst $filler] ne "NULL"} {error "occupied or duplicate $filler"}
    dict set used $filler 1
    set out [$src findITerm Y]
    if {[$out getNet] ne $net || [llength [$net getITerms]]!=2 || [llength [$net getBTerms]]} {error "not a two-terminal net $netname"}
    set load [lindex [$net getITerms] 0]
    if {$load eq $out} {set load [lindex [$net getITerms] 1]}
    set target "[[$load getInst] getName]/[[$load getMTerm] getName]"
    if {[string map [list "\\" ""] $target] ne $pin || ![$load isInputSignal]} {error "wrong sink $target $pin"}
    set p [get_pins -quiet [list $pin]]
    if {[llength $p]!=1 || [sta::sta_to_db_pin $p] ne $load} {
        set p [get_pins -quiet [list $target]]
        if {[llength $p]!=1 || [sta::sta_to_db_pin $p] ne $load} {error "cannot resolve $target"}
    }
    incr N
    set gate [sta::sta_to_db_inst [insert_buffer -buffer_cell $master -load_pins $p -buffer_name act_boost_$N -net_name act_new_$N]]
    set a [[$gate findITerm A] getNet];set b [[$gate findITerm Y] getNet]
    if {$a eq $b || [$out getNet] ne $a || [$load getNet] ne $b || [llength [$a getITerms]]!=2 || [llength [$b getITerms]]!=2} {error "incorrect split on $pin"}
    $gate setOrient [dict get {N R0 FS MX} $orient]
    $gate setLocation $x $y
    $gate setPlacementStatus PLACED
    lappend pairs [list $gate $a $b]
    if {$N%500==0} {puts "INSERT $N"}
}
close $f
if {$N!=2763 || $orig+$N != [llength [$db getInsts]]} {error "incomplete trial"}
global_connect
set detached 0
foreach item $pairs {
    lassign $item gate a b
    foreach key {VDD VSS} {
        set t [$gate findITerm $key]
        if {$t eq "NULL" || [$t getNet] ne [$db findNet $key]} {error "missing $key"}
    }
    foreach n [list $a $b] {
        set wire [$n getWire]
        if {$wire ne "NULL"} {odb::dbWire_destroy $wire; incr detached}
    }
}
set bad [check_placement -placeable -verbose]
puts "DPL_RETURN <$bad>"
if {$bad ne "" && $bad ne "0"} {error "unexpected checker result $bad"}
puts "PHYSICAL_OK cells=$N supplies=[expr {2*$N}] reroute=[expr {2*$N}] detached=$detached native_check=passed"
