# Read-only audit of the actual post-repair database, not nominal placement.
read_db $::env(HBF_ODB)
set block [ord::get_db_block]
if {[$block getName] ne "hbf_dat"} {error "unexpected top"}
set units [$block getDbUnitsPerMicron]
set die [$block getDieArea]
set core [$block getCoreArea]
puts "DIE [$die xMin] [$die yMin] [$die xMax] [$die yMax] $units"
puts "CORE [$core xMin] [$core yMin] [$core xMax] [$core yMax] $units"
set nr 0
foreach inst [$block getInsts] {
  set master [$inst getMaster]
  if {![$master isBlock]} continue
  set box [$inst getBBox]
  puts "MACRO [$master getName] [$inst getName] [$box xMin] [$box yMin] [$box xMax] [$box yMax] [$inst getOrient]"
  incr nr
}
if {$nr != 11} {error "expected 11 macros"}
puts "COUNTS instances [llength [$block getInsts]] nets [llength [$block getNets]] terminals [llength [$block getBTerms]]"
check_placement -placeable -verbose
puts "PLACEMENT_OK"
puts "GRID_API [lsort [info commands ::odb::dbGCellGrid_*]]"
