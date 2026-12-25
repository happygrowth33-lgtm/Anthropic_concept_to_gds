# Registers beside the pins that they serve, in 24 rows at the upper and 24 at the lower edge, and the clock line
# between the edges. Everything else (inverters, repeaters, trees) is left to the tools.
source /proj/flow/pins.tcl
set dbu [expr {double([[ord::get_db_tech] getDbUnitsPerMicron])}]
proc is_reg {inst} { return [[$inst getMaster] isSequential] }
# the register that drives a port, through any number of cells with one input
proc reg_of {port} {
  set net [[$::block findBTerm $port] getNet]
  for {set n 0} {$n < 6} {incr n} {
    set it [$net getFirstOutput]
    if {$it eq "NULL"} { return "" }
    set inst [$it getInst]
    if {[is_reg $inst]} { return $inst }
    set net ""
    foreach t [$inst getITerms] { if {[$t isInputSignal] && [$t getNet] ne "NULL"} { set net [$t getNet] } }
    if {$net eq ""} { return "" }
  }
  return ""
}
proc x_of {port} { set b [lindex [[$::block findBTerm $port] getBPins] 0]; set bb [$b getBBox]; return [expr {([$bb xMin] + [$bb xMax]) / 2}] }

# rows from below: origin, orientation, what is taken by tap cells
set rows {}
foreach r [$block getRows] { set bb [$r getBBox]; dict set R [$bb yMin] $r }
set ys [lsort -integer [dict keys $R]]
set taken [dict create]
foreach i [$block getInsts] {
  if {[$i isPlaced]} { set bb [$i getBBox]; dict lappend taken [$bb yMin] [$bb xMin] [$bb xMax] }
}
set site [[lindex [$block getRows] 0] getSite]; set sw [$site getWidth]
set x_lo [[[lindex [$block getRows] 0] getBBox] xMin]; set x_hi [[[lindex [$block getRows] 0] getBBox] xMax]
proc put_inst {inst x y} {                       ;# at the free place in row y that is nearest to the right of x
  global R taken sw x_lo x_hi
  set w [[$inst getMaster] getWidth]
  set x [expr {$x_lo + round(double(max($x, $x_lo) - $x_lo) / $sw) * $sw}]
  if {$x + $w > $x_hi} { set x [expr {$x_hi - $w}] }
  set used [expr {[dict exists $taken $y] ? [dict get $taken $y] : {}}]
  for {set again 1} {$again} {} {
    set again 0
    foreach {a b} $used { if {$x < $b && $x + $w > $a} { set x $b; set again 1 } }
  }
  if {$x + $w > $x_hi} { error "row at $y is full" }
  $inst setOrient [[dict get $R $y] getOrient]
  $inst setLocation $x $y
  $inst setPlacementStatus FIRM
  dict lappend taken $y $x [expr {$x + $w}]
}
# ports -> their registers at one edge; the first rows stay free for the cells between register and pin
proc place_edge {ports from_top extra} {
  global ys
  set l {}
  foreach p $ports {
    set r [reg_of $p]
    if {$r eq ""} { puts "no register behind $p"; continue }
    if {[$r isPlaced] || [dict exists $::seen [$r getName]]} continue
    dict set ::seen [$r getName] 1
    lappend l [list [x_of $p] $r]
  }
  foreach e $extra { lappend l $e }
  set k 0
  foreach e [lsort -integer -index 0 $l] {
    set n [expr {4 + ($k * 7) % 24}]
    set y [lindex $ys [expr {$from_top ? "end-$n" : $n}]]
    put_inst [lindex $e 1] [expr {[lindex $e 0] - [[[lindex $e 1] getMaster] getWidth] / 2}] $y
    incr k
  }
  puts "[llength $l] registers at the [expr {$from_top ? "upper" : "lower"}] edge"
}
set seen [dict create]
set up {}; set dn {}; set cmd {}
foreach b [$block getBTerms] {
  set n [$b getName]
  if {[regexp {^u_n(q|p|r)} $n]} { lappend up $n } elseif {[regexp {^d_n(i|d)|^rst_n_o} $n]} { lappend dn $n } elseif {[regexp {^u_nc} $n]} { lappend cmd [x_of $n] }
}
place_edge $dn 0 {}
# all other registers are those of the commands: at the upper edge, spread over the places of their pins
set rest {}; set cmd [lsort -integer $cmd]; set k 0
foreach i [$block getInsts] {
  if {[is_reg $i] && ![dict exists $seen [$i getName]] && ![string match u_clk* [$i getName]]} {
    set isup 0
    foreach t [$i getITerms] { if {[$t isOutputSignal]} { set o [$t getNet] } }
    lappend rest $i
  }
}
set upregs [dict create]
foreach p $up { set r [reg_of $p]; if {$r ne ""} { dict set upregs [$r getName] 1 } }
set extra {}
foreach i $rest { if {![dict exists $upregs [$i getName]]} { lappend extra [list [lindex $cmd [expr {($k * 7) % [llength $cmd]}]] $i]; incr k } }
puts "$k registers of the commands"
place_edge $up 1 $extra
# clock line: w0 at the upper edge below the pin, w4 at the lower edge, w5 drives the pin of the next macro
set xc [x_of clk]
set n [llength $ys]
foreach {name row dx} [list u_w0 [expr {$n - 3}] 0  u_u [expr {$n - 3}] 2.0  u_w1 [expr {$n * 3 / 4}] 0  u_w2 [expr {$n / 2}] 0  u_w3 [expr {$n / 4}] 0  u_w4 2 0  u_d 2 2.0  u_w5 2 -2.0] {
  set i [$block findInst "u_clk.$name"]
  if {$i eq "NULL"} { set i [$block findInst "u_clk/$name"] }
  put_inst $i [expr {$xc + int($dx * $dbu)}] [lindex $ys $row]
  $i setDoNotTouch 1
}
