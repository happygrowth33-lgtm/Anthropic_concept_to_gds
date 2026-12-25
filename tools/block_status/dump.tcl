# every cell of a database: x y w h kind (um x 1000), the macros with name and orientation, the clock nets as driver -> sinks, the pins of the block
proc dump {odb out} {
  if {[info commands ord::reset_db] ne ""} {}
  set db [odb::dbDatabase_create]
  odb::read_db $db $odb
  set b [[$db getChip] getBlock]; set u [$b getDbUnitsPerMicron]; set d [$b getDieArea]; set f [open $out w]
  puts $f "die $u [$d xMin] [$d yMin] [$d xMax] [$d yMax] [$b getName]"
  foreach i [$b getInsts] {
    set m [$i getMaster]; set n [$m getName]
    if {![$i isPlaced]} { puts $f "u $n"; continue }
    set x [$i getBBox]; set g "[$x xMin] [$x yMin] [$x xMax] [$x yMax]"
    if {[$m isBlock]} { puts $f "M $g $n [$i getOrient] [$i getName]"; continue }
    if {[string match TAP* $n] || [string match FILL* $n] || [string match DECAP* $n]} { puts $f "t $g"; continue }
    set name [$i getName]
    if {[string match clkbuf* $name] || [string match clkload* $name] || [string match delaybuf* $name] || [string match *_clkbuf* $name] || [string match ct_* $name]} { set k c
    } elseif {[string match DFF* $n] || [string match SDF* $n] || [string match DHL* $n] || [string match DLL* $n] || [string match DLH* $n]} { set k r
    } elseif {[string match ICG* $n]} { set k g
    } elseif {[string match hold* $name]} { set k h
    } elseif {[string match BUF* $n] || [string match HB* $n] || [string match CKINV* $n] || [string match INV* $n]} { set k b
    } else { set k l }
    puts $f "$k $g"
  }
  set nc 0
  foreach n [$b getNets] {
    if {[$n getSigType] ne "CLOCK"} { continue }
    incr nc; set p {}; set drv {}
    foreach t [$n getITerms] { set q [[$t getInst] getBBox]; set c "[expr {([$q xMin]+[$q xMax])/2}] [expr {([$q yMin]+[$q yMax])/2}]"; if {[$t isOutputSignal]} { set drv $c } else { lappend p {*}$c } }
    if {$drv eq ""} { foreach t [$n getBTerms] { foreach bp [$t getBPins] { set q [$bp getBBox]; set drv "[expr {([$q xMin]+[$q xMax])/2}] [expr {([$q yMin]+[$q yMax])/2}]" } } }
    puts $f "C $drv $p"
  }
  close $f; puts "dumped $out [llength [$b getInsts]] cells, $nc clock nets"
  odb::dbDatabase_destroy $db
}
foreach line [split [string trim [read [open /t/list.txt]]] "\n"] {
  lassign $line name path
  if {[file exists /t/out/$name.txt.ok]} { continue }
  set t0 [clock seconds]
  if {[catch {dump /s/$path /t/out/$name.txt} e]} { puts "ERROR $name $e" } else { close [open /t/out/$name.txt.ok w]; puts "$name [expr {[clock seconds]-$t0}] s" }
}
