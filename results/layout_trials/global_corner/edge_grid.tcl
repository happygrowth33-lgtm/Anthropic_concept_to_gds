# Preserve original GCELLS, including fractional track reservations from CUGR.
# Store X ascending within each row. Each pair is capacity and usage in hundredths of a track.
read_db $::env(EDGE_DB)
set db [ord::get_db_block]
set size [$db getDieArea]
set grid [$db getGCellGrid]
set xlist [$grid getGridX]
set ylist [$grid getGridY]
set nx [llength $xlist]
set ny [llength $ylist]
if {[lindex $xlist 0]!=0 || [lindex $xlist end]!=570*($nx-1) || [lindex $ylist 0]!=0 || [lindex $ylist end]!=570*($ny-1)} {error "grid"}
puts "GRID_SIZE [$db getName] $nx $ny [$size xMax] [$size yMax]"
foreach level {6 7 5 4} {
 set f [open $::env(EDGE_DEST)/M$level.bin wb]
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
