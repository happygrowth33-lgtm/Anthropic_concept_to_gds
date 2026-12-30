# Geometric and topological check of the saved 5_2_route.odb before fill.
read_db $::env(ROUTE_DB)
set block [ord::get_db_block]
if {[$block getName] ne "weight_stage_ctl" || [$block getDbUnitsPerMicron] != 1000} {error "wrong input"}
source [file join [file dirname [info script]] weight_plan.tcl]
set known [dict create]
set locations [dict create]
set moved 0
set pg 0
foreach fix $fixes {
    lassign $fix netName driver original count x y buffer loads
    set stem [$block findNet $netName]
    if {$stem eq "NULL" || [[[$stem getFirstOutput] getInst] getName] ne $driver} {error "changed driver on $netName"}
    set out [[$block findITerm [lindex $loads 0]] getNet]
    set inst [[$out getFirstOutput] getInst]
    set name [$inst getName]
    if {![string match "eco_slew_*" $name] || [[$inst getMaster] getName] ne $buffer} {error "wrong instance $name"}
    if {[[[$inst findITerm A] getNet] getName] ne $netName} {error "unexpected input at $name"}
    if {[[[$inst findITerm Y] getNet] getName] ne [$out getName]} {error "unexpected output at $name"}
    if {[llength [$out getITerms]] != [llength $loads]+1} {error "wrong load count on [$out getName]"}
    if {[llength [$stem getITerms]] != $count+2-[llength $loads]} {error "wrong remaining load count on $netName"}
    foreach sink $loads {
        if {[[[$block findITerm $sink] getNet] getName] ne [$out getName]} {error "moved load lost $sink"}
        incr moved
    }
    foreach pin {VDD VSS} {
        if {[[[$inst findITerm $pin] getNet] getName] ne $pin} {error "wrong power pin on $name"}
        incr pg
    }
    foreach net [list $stem $out] {
        if {[$net getWire] eq "NULL"} {error "missing wire [$net getName]"}
        dict set known [$net getName] 1
    }
    dict set locations $name [$inst getLocation]
    puts "REOPENED $netName [$out getName] $name [$inst getLocation] [llength $loads]"
}
set tie [$block findNet net326]
if {[$tie getWire] eq "NULL" || [[[$tie getFirstOutput] getInst] getName] ne "_150343__327"} {error "net326"}
dict set known net326 1
if {[dict size $known]!=21 || [dict size $locations]!=10 || $moved!=91 || $pg!=20} {error "incomplete edits"}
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
puts "ECO_REOPEN_OK nets=[dict size $known] cells=[dict size $locations] sinks=$moved power_pins=$pg"
