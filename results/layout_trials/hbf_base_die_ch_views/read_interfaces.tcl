# Dump the network endpoints at the hard macro boundaries of an HBF channel.
read_db /tmp/in/$::env(STEM).odb
set b [ord::get_db_block]
if {[$b getName] ne "hbf_base_die_ch"} {error "not an HBF channel"}
set fd [open /tmp/tables/ports.tsv w]
set fi [open /tmp/tables/blocks.tsv w]
puts $fd "net\tinst\tmaster\tpin\tdirection\tterminals\tports"
puts $fi "inst\tmaster\tstatus\torient\tx\ty\tw\th"
set blocks 0
set n 0
set sparse 0
foreach i [$b getInsts] {
    if {![$i isBlock]} {continue}
    incr blocks
    set m [$i getMaster]
    set bb [$i getBBox]
    puts $fi "[$i getName]\t[$m getName]\t[$i getPlacementStatus]\t[$i getOrient]\t[$bb xMin]\t[$bb yMin]\t[$m getWidth]\t[$m getHeight]"
    foreach term [$i getITerms] {
        set mt [$term getMTerm]
        if {[$mt getSigType] in {POWER GROUND}} {continue}
        set net [$term getNet]
        if {$net eq "NULL"} {incr sparse; continue}
        if {[$net getSigType] in {POWER GROUND}} {continue}
        puts $fd "[$net getName]\t[$i getName]\t[$m getName]\t[$mt getName]\t[$mt getIoType]\t[llength [$net getITerms]]\t[llength [$net getBTerms]]"
        incr n
    }
}
close $fd
close $fi
if {$blocks!=9} {error "unexpected number of cores"}
puts "STRIP_ENDPOINTS $blocks macros $n terminals $sparse unconnected"
