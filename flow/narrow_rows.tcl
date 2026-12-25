# Pieces of rows narrower than NARROW_ROWS um go away, with the tap cells at their ends: gaps between macros into which no pair of power stripes fits.
# POST_TAPCELL_TCL of <block>.mk.
set b [ord::get_db_block]; set lim [expr {$::env(NARROW_ROWS) * [$b getDbUnitsPerMicron]}]; array unset gone; set n 0; set k 0
foreach r [$b getRows] { set x [$r getBBox]; if {[$x xMax] - [$x xMin] < $lim} { lappend gone([$x yMin]) [$x xMin] [$x xMax]; odb::dbRow_destroy $r; incr n } }
foreach i [$b getInsts] {
  if {![string match TAPCELL* [[$i getMaster] getName]]} { continue }
  set x [$i getBBox]; if {![info exists gone([$x yMin])]} { continue }
  foreach {l h} $gone([$x yMin]) { if {[$x xMin] >= $l && [$x xMax] <= $h} { odb::dbInst_destroy $i; incr k; break } }
}
puts "narrow_rows: $n pieces of rows below $::env(NARROW_ROWS) um and $k tap cells taken out"
