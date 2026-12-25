# Beside npu_mid_core the chain of the strips crosses the spine: on M4 at 2 to 31 um above its lower edge, on M6 at 4 to 131 um. No row of cells under
# the former (via stacks and rails of the supplies would touch them), no metal 6 in the latter.
source /proj/flow/npu_spine_places.tcl
set sp_block [ord::get_db_block]
proc sp_shut {layer y0 y1} { odb::dbObstruction_create [ord::get_db_block] [[ord::get_db_tech] findLayer $layer] 0 {*}[lmap v [list $y0 5.184 $y1] { ord::microns_to_dbu [format %.3f $v] }] }
sp_shut M4 [expr {$::sp_low + 1.5}] [expr {$::sp_low + 31.5}]
sp_shut M6 [expr {$::sp_low + 3.5}] [expr {$::sp_low + 131.5}]
foreach y $::sp_keep { sp_shut M4 [expr {$y - 0.012}] [expr {$y + 0.012}] }
set k 0
foreach r [$sp_block getRows] {
  set b [$r getBBox]
  if {[ord::dbu_to_microns [$b yMax]] > $::sp_low + 1.2 && [ord::dbu_to_microns [$b yMin]] < $::sp_low + 31.8} { odb::dbRow_destroy $r; incr k }
}
puts "spine: $k rows taken away"
