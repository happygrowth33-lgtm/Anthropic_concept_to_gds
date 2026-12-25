# Every output cell at its pin, the registers of the reset where clock and reset come in; so nothing is left for the global placer.
source /proj/flow/npu_spine_places.tcl
foreach i [[ord::get_db_block] getInsts] {
  if {[$i isFixed]} { continue }
  set y $::sp_root; set x 1.0
  foreach t [$i getITerms] {
    set n [$t getNet]
    if {[$t isOutputSignal] && $n ne "NULL" && [llength [$n getBTerms]]} { set y [sp_y [string map {\\ {}} [[lindex [$n getBTerms] 0] getName]]]; set x [expr {4.4 - [ord::dbu_to_microns [[$i getMaster] getWidth]]}] }
  }
  $i setLocation [ord::microns_to_dbu [format %.3f $x]] [ord::microns_to_dbu [format %.3f [expr {0.54 + 0.27 * round(($y - 0.675) / 0.27)}]]]
  $i setPlacementStatus PLACED
}
rename global_placement sp_gpl
proc global_placement {args} { puts "spine: all cells are placed by npu_spine_place.tcl" }
