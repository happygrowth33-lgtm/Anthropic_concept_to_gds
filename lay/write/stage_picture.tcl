# Boxes of all cells of a stage for stage_picture.py: kind x0 y0 x1 y1 in nm. STAGE=4_1_cts.odb
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
set block [ord::get_db_block]; set u [expr {[$block getDbUnitsPerMicron] / 1000.0}]; set f [open /work/boxes.txt w]
set d [$block getDieArea]; puts $f "die [expr {round([$d xMin] / $u)}] [expr {round([$d yMin] / $u)}] [expr {round([$d xMax] / $u)}] [expr {round([$d yMax] / $u)}]"
foreach i [$block getInsts] {
  set m [$i getMaster]; set n [$m getName]; set k logic
  if {[$m isBlock]} { set k memory } elseif {[string match DFF* $n]} { set k register } elseif {[string match ICG* $n]} { set k clock } elseif {[string match TAP* $n] || [$m isFiller]} { continue } elseif {[string match HB* $n]} { set k hold
  } elseif {[string match BUFx* $n]} { set k repeater; foreach t [$i getITerms] { if {[$t isOutputSignal] && [set net [$t getNet]] ne "NULL" && [$net getSigType] eq "CLOCK"} { set k clock } } }
  set b [$i getBBox]; puts $f "$k [expr {round([$b xMin] / $u)}] [expr {round([$b yMin] / $u)}] [expr {round([$b xMax] / $u)}] [expr {round([$b yMax] / $u)}]"
}
foreach p [$block getBTerms] { foreach q [$p getBPins] { set b [$q getBBox]; puts $f "pin [expr {round([$b xMin] / $u)}] [expr {round([$b yMin] / $u)}] [expr {round([$b xMax] / $u)}] [expr {round([$b yMax] / $u)}]"; break } }
close $f; exit
