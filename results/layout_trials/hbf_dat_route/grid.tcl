# Read only. Probe the routing capacity and usage stored at each marker.
read_db $::env(HBF_ODB)
set b [ord::get_db_block]
set grid [$b getGCellGrid]
if {$grid eq "NULL"} {error "no grid"}
set gx [$grid getGridX]
set gy [$grid getGridY]
puts "GRID [llength $gx] [llength $gy] [lrange $gx 0 2] [lrange $gy 0 2]"
set layers {}
foreach name {M2 M3 M4 M5 M6 M7} {lappend layers [[ord::get_db_tech] findLayer $name]}
set f [open $::env(HBF_REPORT) r]
set k 0
while {[gets $f line] >= 0} {
 if {![regexp {bbox = \(([0-9.]+), ([0-9.]+)\) - \(([0-9.]+), ([0-9.]+)\)} $line -> l d r u]} continue
 set x [$grid getXIdx [expr {round(($l+$r)*500)}]]
 set y [$grid getYIdx [expr {round(($d+$u)*500)}]]
 set record [list CELL $k $x $y]
 foreach layer $layers {
   lappend record [$grid getCapacity $layer $x $y] [$grid getUsage $layer $x $y]
 }
 puts [join $record]
 incr k
}
close $f
puts "CELLS $k"
