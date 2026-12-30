# Apply to a copy of the GRT database only. Never change any netlist or placement object.
read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "wrong design"}
set folder $::env(EDGE_DEST)
set tech [ord::get_db_tech]
for {set i 1} {$i<=7} {incr i} {set layer(M$i) [$tech findLayer M$i]}
set f [open $folder/trial.tsv r]
gets $f header
set count 0
set term 0
set modified {}
while {[gets $f line]>=0} {
    lassign [split $line "\t"] name a b t c x y u v
    set n [$db findNet $name]
    if {$n eq "NULL" || [$n getWire] ne "NULL" || $c!=0} {error "net $name"}
    if {![dict exists $modified $name]} {
        if {![llength [$n getGuides]]} {error "no original guides"}
        $n clearGuides
        dict set modified $name 1
    }
    set box [odb::new_Rect $x $y $u $v]
    set g [odb::dbGuide_create $n $layer($a) $layer($b) $box $c]
    if {$g eq "NULL"} {error "failed $name"}
    $g setIsConnectedToTerm $t
    incr count
    incr term $t
}
close $f
if {[dict size $modified]!=140 || $term!=289} {error "incomplete net selection"}
write_db $folder/short.odb
puts "EDGE_GUIDES_CHANGED [dict size $modified] $count $term"
