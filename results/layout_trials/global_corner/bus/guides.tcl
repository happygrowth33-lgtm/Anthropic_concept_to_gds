# Every driver output after the boundary buffer, using the reopened edge A database.
read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "wrong block"}
set d $::env(EDGE_DEST)
set links [open $d/links.tsv r]
set g [open $d/outputs.tsv w]
puts $g "net\tlayer\tvia_layer\tterminal\tcongested\tx1\ty1\tx2\ty2"
gets $links header
set count 0
set guides 0
set named {}
while {[gets $links line]>=0} {
    lassign [split $line "\t"] bit stage name driver x y sink u v pin model
    if {$stage==0} {continue}
    if {[dict exists $named $name]} {error "duplicate $name"}
    dict set named $name 1
    set net [$db findNet $name]
    if {$net eq "NULL" || [$net getWire] ne "NULL" || [llength [$net getITerms]]!=2} {error "nonlocal $name"}
    foreach c [$net getGuides] {
        set b [$c getBox]
        puts $g [join [list $name [[$c getLayer] getName] [[$c getViaLayer] getName] [$c isConnectedToTerm] [$c isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
        incr guides
    }
    incr count
    if {$count%4096==0} {puts "BUS_GUIDES $count $guides"}
}
close $links
close $g
if {$count!=34272} {error "missing buffer outputs"}
puts "BUS_DUMP $count $guides"
