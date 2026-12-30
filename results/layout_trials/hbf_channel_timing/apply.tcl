# Refuse any change outside the listed parity and owed[2] gates. No disconnect or connect.
set db [ord::get_db_block]
set seen {}
proc bindings {inst} {
    set a {}
    foreach p [$inst getITerms] {
        set n [$p getNet]
        lappend a [list [[$p getMTerm] getName] [expr {$n eq "NULL" ? "-" : [$n getName]}]]
    }
    return [lsort $a]
}
set f [open /tmp/out/changes.tsv r]
while {[gets $f line]>=0} {
    lassign [split $line "\t"] name from ox oy oo target x y o
    if {![regexp {^_256(7[1-9]|9[345])_$} $name] || [dict exists $seen $name]} {error "unexpected gate $name"}
    set i [$db findInst $name]
    if {[$i isFixed] || [$i getPlacementStatus] ne "PLACED"} {error "$name is not movable"}
    set box [$i getBBox]
    if {[[$i getMaster] getName] ne $from || [$i getOrient] ne $oo || [$box xMin]!=$ox || [$box yMin]!=$oy} {error "changed baseline at $name"}
    set pins [bindings $i]
    if {$from ne $target} {
        if {![regexp {^XN?OR2x1_ASAP7_75t_R$} $from] || $target ne [string map {2x1_ 2x2_} $from]} {error "invalid resize $name"}
        set master [[ord::get_db] findMaster $target]
        if {$master eq "NULL" || [$master getWidth]!=594 || [$master getHeight]!=270} {error "unknown library geometry"}
        $i swapMaster $master
    }
    $i setOrient $o
    $i setLocation $x $y
    set box [$i getBBox]
    if {[bindings $i] ne $pins || [[$i getMaster] getName] ne $target || [$i getOrient] ne $o || [$box xMin]!=$x || [$box yMin]!=$y} {error "verification failed at $name"}
    dict set seen $name 1
    puts "VERIFIED $name $target $x $y $o"
}
close $f
if {[dict size $seen] ni {8 9 12}} {error "incomplete trial"}
set local {}
foreach gate [dict keys $seen] {
    foreach t [[$db findInst $gate] getITerms] {
        set n [$t getNet]
        if {$n ne "NULL" && [$n getSigType] ni {POWER GROUND}} {dict set local [$n getName] $n}
    }
}
# Include AND2 in the sizing-only case, independent of resize.
foreach t [[$db findInst _25678_] getITerms] {
    set n [$t getNet]
    if {$n ne "NULL" && [$n getSigType] ni {POWER GROUND}} {dict set local [$n getName] $n}
}
set count [expr {[dict size $seen]==12 ? 26 : 19}]
if {[dict size $local]!=$count} {error "unexpected signal net count"}
dict for {name n} $local {
    if {[llength [$n getBTerms]]} {error "unexpected boundary terminal"}
    set xs {}; set ys {}
    foreach term [$n getITerms] {
        lassign [$term getAvgXY] ok x y
        if {!$ok} {error "no coordinate"}
        lappend xs $x; lappend ys $y
    }
    puts "SPAN $name [expr {[tcl::mathfunc::max {*}$xs]-[tcl::mathfunc::min {*}$xs]+[tcl::mathfunc::max {*}$ys]-[tcl::mathfunc::min {*}$ys]}]"
}
