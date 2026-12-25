# positions of all flat cells and, with the netlist, the box of every net: for look.py
read_db $::env(ODB); set b [ord::get_db_block]
set f [open /o/cells.txt w]
foreach i [$b getInsts] { set m [$i getMaster]; if {[$i isBlock] || [string match TAP* [$m getName]] || [string match FILL* [$m getName]] || [string match DECAP* [$m getName]]} continue
  set bb [$i getBBox]; puts $f "[expr {[$bb xMin] / 1000.0}] [expr {[$bb yMin] / 1000.0}] [expr {[$m getWidth] * [$m getHeight] / 1e6}] [$m getName] [$i getName]" }
close $f
set f [open /o/nets.txt w]
foreach n [$b getNets] { if {[$n isSpecial] || [$n getSigType] in {POWER GROUND}} continue
  set bb [$n getTermBBox]; puts $f "[expr {([$bb dx] + [$bb dy]) / 1000.0}] [expr {[$n getITermCount] + [$n getBTermCount]}] [expr {[$bb xMin] / 1000.0}] [expr {[$bb yMin] / 1000.0}] [expr {[$bb xMax] / 1000.0}] [expr {[$bb yMax] / 1000.0}] [$n getName]" }
close $f
exit
