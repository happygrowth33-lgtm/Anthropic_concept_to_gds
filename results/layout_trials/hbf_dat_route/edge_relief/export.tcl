# Read the canonical post-repair DB, without running route or resizing.
read_db /tmp/db/5_1_grt.odb
set db [ord::get_db_block]
if {[$db getName] ne "hbf_dat" || [llength [$db getNets]]!=94825 ||
    [llength [$db getInsts]]!=100181 || [$db getDbUnitsPerMicron]!=1000} {error "incorrect input"}
set labels {}
set f [open /tmp/design/marker_nets.txt]
while {[gets $f k]>=0} {dict lappend labels $k marker}
close $f
set f [open /tmp/design/tt_pins.txt]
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
if {$num!=50} {error "bad TT pin count $num"}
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
set size [$db getDieArea]
set grid [$db getGCellGrid]
set xlist [$grid getGridX]
set ylist [$grid getGridY]
set nx [llength $xlist]
set ny [llength $ylist]
if {[lindex $xlist 0]!=0 || [lindex $xlist end]!=570*($nx-1) || [lindex $ylist 0]!=0 || [lindex $ylist end]!=570*($ny-1)} {error "grid"}
puts "GRID_SIZE [$db getName] $nx $ny [$size xMax] [$size yMax]"
foreach level {6 7 5 4 3 2} {
 set f [open /work/M$level.bin wb]
 fconfigure $f -translation binary
 set layer [[ord::get_db_tech] findLayer M$level]
 set total 0
 for {set j 0} {$j<$ny} {incr j} {
   set values {}
   for {set i 0} {$i<$nx} {incr i} {
     set cap [expr {round(100*[$grid getCapacity $layer $i $j])}]
     set used [expr {round(100*[$grid getUsage $layer $i $j])}]
     if {$cap<0 || $cap>=32768 || $used<0 || $used>=32768} {error "grid values $cap $used"}
     lappend values $cap $used
     if {$used>$cap+1} {incr total}
   }
   puts -nonewline $f [binary format s* $values]
 }
 close $f
 puts "EDGE_GRID M$level $total"
}
puts "GRID_READY [$db getName]"
