# Measure each actual leaf pin. SRAMs share the project's macro clock limit.
source [file join [file dirname [info script]] screen.tcl]
set db [ord::get_db_block]
set n 0
set slow 0
set maximum 0
set tags {}
foreach inst [$db getInsts] {
    if {![$inst isBlock]} continue
    set name [$inst getName]
    set p [get_pins "$name/clk"]
    if {[llength $p]!=1} {error "clock lookup $name"}
    set sig [[[$inst findITerm clk] getNet] getName]
    dict set tags $sig 1
    set actual [get_property $p slew_max]
    puts "RAM_SLEW $sig $name $actual"
    sta::report_arrival $p
    incr n
    if {$actual>100} {incr slow}
    set maximum [expr {max($maximum,$actual)}]
}
if {$n!=31} {error "clock count $n"}
puts "RAM_TOTAL $n $slow $maximum"
set result $::env(BRANCH_PLAN)
if {[info exists ::env(RAM_CHANGE)]} {set result $::env(RAM_CHANGE)}
if {[info exists ::env(RAM_EXTRA)]} {set result $::env(RAM_EXTRA)}
set tag [open $result/targets.txt w]
foreach id [lsort [dict keys $tags]] {
    puts $tag "TARGET $id"
    set net [$db findNet $id]
    foreach it [$net getITerms] {
        set i [$it getInst]
        puts "RAM_LEAF $id [$i getName] [[$it getMTerm] getName] [[$i getMaster] getName] [$i getLocation]"
    }
}
close $tag
set ::env(TARGETS) $::env(BRANCH_PLAN)/targets.txt
set ::env(DUMP_TSV) $result/ram_guides.tsv
source [file join [file dirname [info script]] ../../../edge_dump.tcl]
