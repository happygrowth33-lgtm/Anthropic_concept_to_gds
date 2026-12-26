# Repeaters of the long wires between the edge of a tile and the port of a link, at fixed places and the same ones for the clock as for its words. So all
# wires of a link have nearly the same delay. When the tools chose the places themselves, strips of 1 mm spread by 503 ps (docs/notes/notes_soc_noc.md, section 6).
# SOC_WIRES = <left|right> <first, um from the edge> <step> <number> <cell>, several of these one behind the other. All ports lo_* and li_* on that edge.
# Runs behind pins_window.tcl (POST_PDN_TCL): it needs the places of the pins.
if {[info level] > 0} { uplevel #0 [list source [info script]]; return }
set sw_block [ord::get_db_block]; set sw_dbu [ord::microns_to_dbu 1.0]
set sw_die [$sw_block getDieArea]
set sw_rows {}
foreach r [$sw_block getRows] { set b [$r getBBox]; lappend sw_rows [list [$b yMin] [$b yMax] [$b xMin] [$b xMax] $r] }
set sw_rows [lsort -integer -index 0 $sw_rows]
set sw_site [[[lindex $sw_rows 0 4] getSite] getWidth]
array unset sw_used
foreach i [$sw_block getInsts] { if {[$i isPlaced]} { set b [$i getBBox]; lappend sw_used([$b yMin]) [$b xMin] [$b xMax] } }

proc sw_put {inst x y} {                          ;# into the row at y, at x or behind what already stands there
  set k [expr {max(0, min([llength $::sw_rows] - 1, int(double($y - [lindex $::sw_rows 0 0]) / ([lindex $::sw_rows 0 1] - [lindex $::sw_rows 0 0]))))}]
  lassign [lindex $::sw_rows $k] y0 y1 x0 x1 row
  set w [[$inst getMaster] getWidth]
  set x [expr {$x0 + ($x - $x0) / $::sw_site * $::sw_site}]
  for {set again 1} {$again} {} {
    set again 0
    if {[info exists ::sw_used($y0)]} { foreach {a b} $::sw_used($y0) { if {$x < $b && $x + $w > $a} { set x $b; set again 1 } } }
  }
  if {$x + $w > $x1} { error "soc_wires: no room in the row at $y0" }
  $inst setOrient [$row getOrient]; $inst setLocation $x $y0; $inst setPlacementStatus FIRM
  lappend ::sw_used($y0) $x [expr {$x + $w}]
}

proc sw_chain {port xs master k} {                ;# xs: places from the port inwards
  set bterm [$::sw_block findBTerm $port]; set net [$bterm getNet]; set out [expr {[$bterm getIoType] eq "OUTPUT"}]
  set b [[lindex [$bterm getBPins] 0] getBBox]; set y [expr {([$b yMin] + [$b yMax]) / 2}]
  set name [string map {\\ {} [ _ ] {}} $port]
  # what hangs on the port goes to the other end of the chain
  set far [odb::dbNet_create $::sw_block "far_$name"]
  if {[$net getSigType] eq "CLOCK"} { $far setSigType CLOCK }
  foreach t [$net getITerms] { $t disconnect; $t connect $far }
  set here $net; set n [llength $xs]; set s 0
  foreach x $xs {
    incr s
    set next [expr {$s == $n ? $far : [odb::dbNet_create $::sw_block "way_${name}_$s"]}]
    set i [odb::dbInst_create $::sw_block $master "rep_${name}_$s"]
    [$i findITerm [expr {$out ? "Y" : "A"}]] connect $here
    [$i findITerm [expr {$out ? "A" : "Y"}]] connect $next
    sw_put $i [expr {$x + ($k % 2) * ([$master getWidth] + 4 * $::sw_site)}] $y          ;# two columns: the wires lie closer than the rows
    set here $next
    lappend ::sw_new $i
  }
}

set sw_new {}
foreach {edge first step number cell} $::env(SOC_WIRES) {
  set master [[ord::get_db] findMaster $cell]; if {$master eq "NULL"} { error "no cell $cell" }
  set xs {}
  for {set s 0} {$s < $number} {incr s} {
    set x [expr {int(($first + $s * $step) * $sw_dbu)}]
    lappend xs [expr {$edge eq "left" ? [$sw_die xMin] + $x : [$sw_die xMax] - $x}]
  }
  set ports {}
  foreach t [$sw_block getBTerms] {
    if {![regexp {^(.*_)?l[io]_(clk|v|cr|d)(\[|$)} [string map {\\ {}} [$t getName]]]} { continue }
    set b [[lindex [$t getBPins] 0] getBBox]
    if {$edge eq "left" ? [$b xMin] == [$sw_die xMin] : [$b xMax] == [$sw_die xMax]} { lappend ports [list [$b yMin] [$t getName]] }
  }
  set k 0
  foreach p [lsort -integer -index 0 $ports] { sw_chain [lindex $p 1] $xs $master $k; incr k }
  puts "soc_wires: $k wires at the $edge edge, $number repeaters $cell in each, every $step um"
}
global_connect
foreach i $sw_new { $i setDoNotTouch 1 }
