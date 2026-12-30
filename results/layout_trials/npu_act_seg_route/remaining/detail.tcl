# Re-open the alternative guides on a copy. Independently match each cell, pin,
# position and branch against the original candidate tables before routing.
source /tmp/diag/libraries.tcl
read_db /tmp/out/guide.odb
read_sdc /tmp/out/guide.sdc
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
set db [ord::get_db_block]
if {[$db getName] ne "npu_act_seg"} {error "wrong block"}
set targets {};set routedloads {};set n 0
# OpenROAD appends a numeric serial to both instance and new net prefixes.
# Match by unique placement origin, then check serial prefixes and connectivity.
set byxy {}
foreach i [$db getInsts] {
    if {![regexp {^act_boost_[0-9]+$} [$i getName]]} {continue}
    set box [$i getBBox]
    set xy [list [$box xMin] [$box yMin]]
    if {[dict exists $byxy $xy]} {error "duplicate location $xy"}
    dict set byxy $xy $i
}
if {[dict size $byxy]!=3107} {error "gate count [dict size $byxy]"}
foreach file {measured/expanded.tsv remaining/candidate.tsv} {
    set f [open /tmp/diag/$file r]
    if {$file eq "remaining/candidate.tsv"} {gets $f header}
    while {[gets $f row]>=0} {
        if {$file eq "measured/expanded.tsv"} {
            lassign [split $row "\t"] src terms old filler fm x y o
            set port Y;set cell BUFx6f_ASAP7_75t_R
        } else {
            lassign [split $row "\t"] src port old terms nterms cell x y o
        }
        incr n
        set gate [dict get $byxy [list $x $y]]
        if {![regexp [format {^act_boost_%d[0-9]+$} $n] [$gate getName]]} {error "wrong instance [$gate getName] at $n"}
        if {$gate eq "NULL" || [[$gate getMaster] getName] ne $cell || [$gate getPlacementStatus] ne "PLACED"} {error "bad cell $n"}
        set bb [$gate getBBox]
        if {[$bb xMin]!=$x || [$bb yMin]!=$y || [$gate getOrient] ne [dict get {N R0 FS MX} $o]} {error "moved gate $n"}
        foreach pin {VDD VSS} {
            if {[[$gate findITerm $pin] getNet] ne [$db findNet $pin]} {error "rail $n"}
        }
        set a [[$gate findITerm A] getNet]
        set b [[$gate findITerm Y] getNet]
        if {$a ne [$db findNet $old] || ![regexp [format {^act_new_%d[0-9]+$} $n] [$b getName]]} {error "wrong nets at $n, expected $old, got [$a getName] and [$b getName]"}
        if {$src eq "PIN"} {set out [$db findBTerm $port]} else {set out [[$db findInst $src] findITerm $port]}
        if {[$out getNet] ne $a} {error "disconnected source $src"}
        set observed {}
        foreach it [$b getITerms] {
            if {![$it isInputSignal]} {continue}
            set name [string map [list "\\" ""] "[[$it getInst] getName]/[[$it getMTerm] getName]"]
            if {[dict exists $routedloads $name]} {error "duplicate pin $name"}
            dict set routedloads $name 1
            lappend observed $name
        }
        if {[lsort $observed] ne [lsort [split $terms ,]] || [llength [$b getBTerms]]} {error "changed load on $n"}
        foreach net [list $a $b] {
            if {[$net getSigType] ne "SIGNAL" || [$net getWire] ne "NULL" || ![llength [$net getGuides]]} {error "bad guide $n"}
            dict set targets [$net getName] $net
        }
    }
    close $f
}
if {$n!=3107 || [dict size $targets]!=6205 || [dict size $routedloads]!=3133} {error "incomplete alternative"}
set bad [check_placement -placeable -verbose]
if {$bad ne "" && $bad ne "0"} {error "placement failed $bad"}
puts "REOPENED [dict size $targets] SIGNALS $n BUFFERS [dict size $routedloads] LOADS"
if {[info exists ::env(VERIFY_ONLY)] && $::env(VERIFY_ONLY)==1} {exit 0}
set_routing_layers -signal M2-M7 -clock M2-M7
detailed_route -output_drc /tmp/out/eco_drc.rpt -output_maze /tmp/out/eco_maze.log -verbose 1 -drc_report_iter_step 5
set errors [detailed_route_num_drvs]
set missing 0
dict for {name net} $targets {if {[$net getWire] eq "NULL"} {incr missing}}
puts "DETAILED_RESULT errors=$errors missing=$missing"
write_db /tmp/out/5_2_route.odb
write_sdc -no_timestamp /tmp/out/5_2_route.sdc
if {$errors!=0 || $missing!=0} {error "route not clean"}
puts "DETAILED_CLEAN"
