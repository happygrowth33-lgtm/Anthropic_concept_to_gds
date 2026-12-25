# positions of all cells of a stage, for view.py: name master x y w h (um)
read_db $::env(ODB); set b [ord::get_db_block]; set u [expr {double([$b getDbUnitsPerMicron])}]; set f [open $::env(OUT) w]
foreach i [$b getInsts] { set m [$i getMaster]; if {[string match TAP* [$m getName]] || [string match *FILL* [$m getName]]} continue; set x [$i getBBox]; puts $f "[string map {{ } _ \\ {}} [$i getName]] [$m getName] [expr {[$x xMin]/$u}] [expr {[$x yMin]/$u}] [expr {[$x getDX]/$u}] [expr {[$x getDY]/$u}]" }
close $f; exit
