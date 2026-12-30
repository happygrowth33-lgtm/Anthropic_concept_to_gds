# Hypothetical placement on a disposable copy of the original ODB only.
source /tmp/diag/insert_expanded.tcl
if {$N!=2786 || $detached!=2786} {error "baseline"}
set more [open /tmp/diag/remaining/candidate.tsv r]
gets $more header
set split_nets {};set split_loads {};set added {};set gates {}
set total_pins 0
while {[gets $more line]>=0} {
    lassign [split $line "\t"] src op netname terms nterms cell x y orient
    set net [$db findNet $netname]
    if {$net eq "NULL" || [$net getSigType] ne "SIGNAL"} {error "unknown signal $netname"}
    if {$src eq "PIN"} {
        set output [$db findBTerm $op]
        if {$output eq "NULL" || [$output getIoType] ne "INPUT"} {error "bad port $op"}
    } else {
        set output [[$db findInst $src] findITerm $op]
        if {$output eq "NULL" || ![$output isOutputSignal]} {error "bad source $src"}
    }
    if {[$output getNet] ne $net} {error "invalid net $netname"}
    set count [expr {[llength [$net getITerms]]+[llength [$net getBTerms]]}]
    if {$count!=$nterms} {error "bad fanout $netname"}
    set names [split $terms ,]; set targets {};set objs {}
    foreach name $names {
        if {[dict exists $split_loads $name]} {error "duplicate $name"}
        set p [get_pins -quiet [list $name]]
        if {[llength $p]!=1} {error "pin lookup $name"}
        set pin [sta::sta_to_db_pin $p]
        if {$pin eq "NULL" || ![$pin isInputSignal] || [$pin getNet] ne $net} {error "bad load $name"}
        set full "[[$pin getInst] getName]/[[$pin getMTerm] getName]"
        if {[string map [list "\\" ""] $full] ne $name} {error "wrong load $name"}
        dict set split_loads $name $pin
        lappend targets [lindex $p 0]; lappend objs $pin
    }
    if {![dict exists $split_nets $netname]} {dict set split_nets $netname $net}
    incr N
    set cell_inst [sta::sta_to_db_inst [insert_buffer -buffer_cell $cell -load_pins $targets -buffer_name act_boost_$N -net_name act_new_$N]]
    if {[[$cell_inst getMaster] getName] ne $cell} {error "bad master $cell"}
    set from [[$cell_inst findITerm A] getNet]
    set to [[$cell_inst findITerm Y] getNet]
    if {$from ne $net || [$output getNet] ne $net || $to eq $net || [llength [$to getBTerms]] || [llength [$to getITerms]]!=1+[llength $names]} {error "bad split $netname"}
    foreach obj $objs {
        if {[$obj getNet] ne $to} {error "lost load $netname"}
    }
    $cell_inst setOrient [dict get {N R0 FS MX} $orient]
    $cell_inst setLocation $x $y
    $cell_inst setPlacementStatus PLACED
    lappend gates $cell_inst
    dict set added [$to getName] $to
    lappend pairs [list $cell_inst $from $to]
}
close $more
if {$N!=3107 || [llength [$db getInsts]]!=$orig+$N || [dict size $split_nets]!=312 || [dict size $added]!=321 || [dict size $split_loads]!=347} {error "incomplete assignment"}
global_connect
foreach gate $gates {
    foreach key {VDD VSS} {
        set t [$gate findITerm $key]
        if {$t eq "NULL" || [$t getNet] ne [$db findNet $key]} {error "missing $key"}
    }
}
dict for {n net} $split_nets {
    set w [$net getWire]
    if {$w eq "NULL"} {error "missing route $n"}
    odb::dbWire_destroy $w
    incr detached
}
set todo {}
foreach pair $pairs {
    foreach n [lrange $pair 1 2] {
        if {[$n getWire] ne "NULL"} {error "stale wire"}
        dict set todo [$n getName] $n
    }
}
if {$detached!=3098 || [dict size $todo]!=6205} {error "wrong net total"}
set bad [check_placement -placeable -verbose]
if {$bad ne "" && $bad ne "0"} {error "placement failure $bad"}
puts "COVERAGE_OK cells=$N supplies=[expr {2*$N}] loads=[expr {2786+[dict size $split_loads]}] reroute=[dict size $todo] detached=$detached native_check=passed"
