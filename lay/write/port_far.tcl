# Where the drivers of output pins with slow edges stand: STAGE, LOAD fF, OVER ps, SHOW lines, NAME pattern
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
source $::env(PLATFORM_DIR)/setRC.tcl; estimate_parasitics -placement
set_load $::env(LOAD) [all_outputs]
set block [ord::get_db_block]; set u [expr {double([$block getDbUnitsPerMicron])}]; set out {}
foreach p [all_outputs] {
  set v [get_property $p slew_max]; if {![string is double -strict $v] || $v <= $::env(OVER)} { continue }
  set port [$block findBTerm [get_full_name $p]]; set net [$port getNet]; set d [$net getFirstOutput]; if {$d eq "NULL"} { continue }
  set b [[lindex [$port getBPins] 0] getBBox]; set i [$d getInst]; set ib [$i getBBox]
  set dx [expr {[$ib xMin] / $u}]; set dy [expr {[$ib yMin] / $u}]; set px [expr {[$b xMin] / $u}]; set py [expr {[$b yMin] / $u}]
  lappend out [list $v [get_full_name $p] [[$i getMaster] getName] $dx $dy $px $py [expr {abs($dx - $px) + abs($dy - $py)}] [llength [$net getITerms]]]
}
set n 0
foreach e [lsort -real -decreasing -index 0 $out] {
  lassign $e v p m dx dy px py l k
  if {[incr n] <= $::env(SHOW)} { puts [format "RESULT %6.0f ps %-14s %-22s from %6.1f %6.1f to %6.1f %6.1f  %5.0f um, %d pins" $v $p $m $dx $dy $px $py $l $k] }
}
foreach e $out { lassign $e v p m dx dy px py l k; set g [regsub -all {\[\d+\]} $p ""]; set y [expr {int($dy / 20) * 20}]; lappend C($g,$y,$m) $l }
foreach k [lsort [array names C]] { set s [lsort -real $C($k)]; puts "GROUP $k: [llength $s] pins, [format {%.0f to %.0f} [lindex $s 0] [lindex $s end]] um" }
exit
