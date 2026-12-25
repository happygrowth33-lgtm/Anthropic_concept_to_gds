# Supplies as in a group, in both halves: straps of M7 at the same places above the pins of the left group and above those of the right one, whose
# step (198.72 um) is no multiple of theirs. Between the halves none: there M7 belongs to the clock of a column, drawn in the level above.
rename add_pdn_stripe tn_stripe
proc tn_get {args key} { set i [lsearch $args $key]; return [expr {$i < 0 ? "" : [lindex $args $i+1]}] }     ;# args also has flags without a value
proc add_pdn_stripe {args} {
  if {[tn_get $args -layer] ne "M7"} { return [tn_stripe {*}$args] }
  set i [lsearch $args -offset]; set o [lindex $args $i+1]
  foreach half {0 198.72} { tn_stripe {*}[lreplace $args $i+1 $i+1 [format %.3f [expr {$o + $half}]]] -number_of_straps 36 }
}
source /proj/flow/pdn.tcl
