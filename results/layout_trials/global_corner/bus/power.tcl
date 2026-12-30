read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "wrong block"}
set h [open $::env(EDGE_CELLS) w]
set count 0
foreach inst [$db getInsts] {
    set master [$inst getMaster]
    set powers {}
    foreach mt [$master getMTerms] {
        if {[$mt getSigType] ni {POWER GROUND}} {continue}
        set pin [$mt getName]
        set net [[$inst findITerm $pin] getNet]
        if {$net eq "NULL"} {set name "-"} else {set name [$net getName]}
        lappend powers "$pin=$name"
    }
    set place [$inst getLocation]
    puts $h [join [list [$inst getName] [$master getName] [$inst getOrient] {*}$place [join [lsort $powers] ,]] "\t"]
    incr count
}
close $h
puts "CELLS_CHECKED $count"
