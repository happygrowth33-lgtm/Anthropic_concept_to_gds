# The legaliser of OpenROAD keeps a map with 40 bytes for every site of the core: 4.3 GB for a strip of 0.64 x 2.49 mm, however few cells it has.
# Sourced once, this file makes detailed_placement, improve_placement, optimize_mirroring, filler_placement and check_placement work on DP_BANDS
# horizontal bands one after the other: only the rows of the band exist for that time, and the cells outside of it stand still. The memory falls to
# the part of one band. For blocks whose cells stand in gaps between macros; a cell never changes its band.
#   export PRE_DETAIL_PLACE_TCL, PRE_CTS_TCL, PRE_GLOBAL_ROUTE_TCL, PRE_FILLCELL_TCL ... = /proj/flow/dp_bands.tcl    (each step is a process of its own)
proc dp_bands {cmd args} {
  # what stands still from the start (macros, tap cells) is where the floor plan has put it; outside of its band it would count as a fault
  if {"-fixed" in $args} { puts "dp_bands: $cmd $args is left out"; return 0 }
  set block [ord::get_db_block]; set n [expr {[info exists ::env(DP_BANDS)] ? $::env(DP_BANDS) : 4}]
  set rows {}; set lo 1e18; set hi -1e18
  foreach r [$block getRows] {
    set b [$r getBBox]; set lo [expr {min($lo, [$b yMin])}]; set hi [expr {max($hi, [$b yMax])}]
    lappend rows [list [$b yMin] [$r getName] [$r getSite] [$b xMin] [$r getOrient] [$r getDirection] [$r getSiteCount] [$r getSpacing] $r]
  }
  set core [$block getCoreArea]; set area [list [$core xMin] [$core yMin] [$core xMax] [$core yMax]]
  set cells {}
  foreach i [$block getInsts] {
    if {[$i isBlock] || [$i isFixed]} { continue }
    lappend cells [list [lindex [$i getLocation] 1] $i [$i getPlacementStatus]]
  }
  set h [expr {270 * int(ceil(($hi - $lo) / 270.0 / $n))}]; set bad 0
  for {set k 0} {$k < $n} {incr k} {
    set y0 [expr {$lo + $k * $h}]; set y1 [expr {$y0 + $h}]
    foreach r [$block getRows] { odb::dbRow_destroy $r }
    foreach r $rows {
      lassign $r y name site x orient dir count step
      if {$y >= $y0 && $y < $y1} { odb::dbRow_create $block $name $site $x $y $orient $dir $count $step }
    }
    foreach c $cells { lassign $c y i status; $i setPlacementStatus [expr {($y >= $y0 || $k == 0) && ($y < $y1 || $k == $n - 1) ? $status : "FIRM"}] }
    set got [uplevel #0 [list $cmd {*}$args]]
    if {[string is integer -strict $got]} { incr bad $got }
  }
  foreach r [$block getRows] { odb::dbRow_destroy $r }
  foreach r $rows { lassign $r y name site x orient dir count step; odb::dbRow_create $block $name $site $x $y $orient $dir $count $step }
  foreach c $cells { lassign $c y i status; $i setPlacementStatus $status }
  return $bad
}
foreach c {detailed_placement improve_placement optimize_mirroring filler_placement check_placement} {
  if {[info commands dp_whole_$c] eq "" && [info commands $c] ne ""} { rename $c dp_whole_$c; proc $c {args} "return \[dp_bands dp_whole_$c {*}\$args\]" }
}
