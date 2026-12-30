# Inspect the routed database using the original 47-site sizing and buffer manifest.
read_db $::env(ROUTE_DB)
set block [ord::get_db_block]
if {[$block getName] ne "npu_rd_lane" || [$block getDbUnitsPerMicron]!=1000} {error "wrong database"}
set changes [open [file join [file dirname [info script]] changes.csv] r]
gets $changes
set seen [dict create]
set touched [dict create]
set count(size) 0
set count(slew) 0
set count(hold) 0
set supply 0
while {[gets $changes line]>=0} {
    if {![string length [string trim $line]]} {continue}
    lassign [split $line ,] kind point old master x y
    incr count($kind)
    if {$kind eq "size"} {
        set inst [$block findInst $point]
        if {$inst eq "NULL"} {error "missing instance $point"}
    } else {
        set sink [$block findITerm $point]
        if {$sink eq "NULL"} {
            set escaped [string map [list "\[" "\\\[" "\]" "\\\]"] $point]
            set sink [$block findITerm $escaped]
        }
        if {$sink eq "NULL"} {error "missing load $point"}
        set branch [$sink getNet]
        set inst [[$branch getFirstOutput] getInst]
        if {![string match "lane_$kind\_*" [$inst getName]]} {error "wrong buffer on $point"}
        if {[llength [$branch getITerms]]!=2 || [[$inst findITerm Y] getNet] ne $branch} {error "wrong branch $point"}
        set stem [[$inst findITerm A] getNet]
        if {$stem eq "NULL" || $stem eq $branch || [$stem getFirstOutput] eq "NULL"} {error "input $point"}
        puts "SPLIT $kind $point [$inst getName] [$stem getName] [$branch getName]"
    }
    if {[[$inst getMaster] getName] ne $master} {error "wrong master $point"}
    set expect [list [expr {round(1000*$x)}] [expr {round(1000*$y)}]]
    if {[$inst getLocation] ne $expect} {error "unexpected site $point [$inst getLocation] vs $expect"}
    foreach pin {VDD VSS} {
        if {[[[$inst findITerm $pin] getNet] getName] ne $pin} {error "bad supply $point $pin"}
        incr supply
    }
    dict set seen [$inst getName] 1
    foreach p [$inst getITerms] {
        set net [$p getNet]
        if {$net eq "NULL" || [$net getSigType] ne "SIGNAL"} {continue}
        if {[$net getWire] eq "NULL"} {error "missing changed wire [$net getName]"}
        dict set touched [$net getName] 1
    }
}
close $changes
if {[dict size $seen]!=47 || $count(size)!=24 || $count(slew)!=20 || $count(hold)!=3 || $supply!=94 || [dict size $touched]!=86} {error "unexpected counts"}
check_placement -placeable -verbose
set total 0
set absent {}
foreach net [$block getNets] {
    if {[$net getSigType] in {POWER GROUND}} {continue}
    if {[llength [$net getITerms]] + [llength [$net getBTerms]] < 2} {continue}
    incr total
    if {[$net getWire] eq "NULL"} {lappend absent [$net getName]}
}
puts "CHECKED signals=$total no_wire=[llength $absent] examples=[lrange $absent 0 4]"
puts "LANE_REOPEN_OK changes=[dict size $seen] routed=[dict size $touched] supply=$supply"
