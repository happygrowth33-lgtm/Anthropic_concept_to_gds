# Read the canonical post-repair DB, without running route or resizing.
read_db /tmp/db/5_1_grt.odb
set db [ord::get_db_block]
if {[$db getName] ne "hbf_dat" || [llength [$db getNets]]!=94825 ||
    [llength [$db getInsts]]!=100181 || [$db getDbUnitsPerMicron]!=1000} {error "incorrect input"}
set labels {}
set f [open /tmp/design/ss_pins.txt]
set loc [open /work/slew.tsv w]
set num 0
while {[gets $f pin]>=0} {
    set sep [string last / $pin]
    set name [string range $pin 0 [expr {$sep-1}]]
    set inst [$db findInst $name]
    if {$inst eq "NULL"} {set inst [$db findInst [string map [list {[} {\[} {]} {\]}] $name]]}
    if {$inst eq "NULL"} {error "missing $name"}
    set it [$inst findITerm [string range $pin [expr {$sep+1}] end]]
    set key [[$it getNet] getName]
    dict lappend labels $key slew
    puts $loc "$pin\t$key"
    incr num
}
close $f
close $loc
if {$num!=6} {error "bad SS pin count $num"}
set a [open /work/terminals.tsv w]
set f [open /work/original.tsv w]
puts $f "net\tlayer\tvia_layer\tterminal\tcongested\tx1\ty1\tx2\ty2"
puts $a "net\tinst\tcell\tpin\tdir\tx\ty"
foreach k [lsort [dict keys $labels]] {
    set n [$db findNet $k]
    if {$n eq "NULL" || [$n getWire] ne "NULL" || [$n getSigType] ne "SIGNAL"} {error "bad net $k"}
    foreach it [$n getITerms] {
        set i [$it getInst]
        set p [$it getMTerm]
        lassign [$it getAvgXY] ok x y
        if {!$ok} {error "pin coordinate $k"}
        puts $a [join [list $k [$i getName] [[$i getMaster] getName] [$p getName] [$p getIoType] $x $y] "\t"]
    }
    foreach p [$n getBTerms] {
        set bb [$p getBBox]
        puts $a [join [list $k PORT PORT [$p getName] [$p getIoType] [expr {([$bb xMin]+[$bb xMax])/2}] [expr {([$bb yMin]+[$bb yMax])/2}]] "\t"]
    }
    foreach g [$n getGuides] {
        set b [$g getBox]
        puts $f [join [list $k [[$g getLayer] getName] [[$g getViaLayer] getName] [$g isConnectedToTerm] [$g isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
    }
}
close $a
close $f
puts "HBF_EXPORT [dict size $labels] $num"
