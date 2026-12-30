# Check original guide trees, terminals and geometry in the 73-net checkpoint.
read_db /tmp/reference/trial.odb
set db [ord::get_db_block]
if {[$db getName] ne "hbf_dat" || [llength [$db getNets]]!=94732 ||
    [llength [$db getInsts]]!=100088 || [$db getDbUnitsPerMicron]!=1000} {error "incorrect input"}
set f [open /tmp/input/nets.txt]
set labels [split [string trim [read $f]] "\n"]
close $f
set num [llength $labels]
if {$num!=14 || [llength [lsort -unique $labels]]!=$num} {error "selection"}
set a [open /work/terminals.tsv w]
set f [open /work/original.tsv w]
puts $f "net\tlayer\tvia_layer\tterminal\tcongested\tx1\ty1\tx2\ty2"
puts $a "net\tinst\tcell\tpin\tdir\tx\ty"
foreach k $labels {
    set n [$db findNet $k]
    if {$n eq "NULL" || [$n getWire] ne "NULL" || [$n getSigType] ne "SIGNAL" || [llength [$n getBTerms]] || [llength [$n getITerms]]<2} {error "bad net $k"}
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
puts "HBF_EXPORT $num"
