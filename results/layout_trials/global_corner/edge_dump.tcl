set db [ord::get_db_block]
set file [open $::env(DUMP_TSV) w]
set tags [open $::env(TARGETS) r]
set keys {}
while {[gets $tags line]>=0} {
 if {[string range $line 0 6] ne "TARGET "} {continue}
 dict set keys [lindex [split $line " "] end] 1
}
close $tags
puts $file "net\tlayer\tvia_layer\tterminal\tcongested\tx1\ty1\tx2\ty2"
foreach name [lsort [dict keys $keys]] {
    set n [$db findNet $name]
    if {$n eq "NULL"} {error "missing net $name"}
    foreach g [$n getGuides] {
        set b [$g getBox]
        puts $file [join [list $name [[$g getLayer] getName] [[$g getViaLayer] getName] [$g isConnectedToTerm] [$g isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
    }
}
close $file
puts "GUIDES_CHECKED [$db getName] [dict size $keys]"
