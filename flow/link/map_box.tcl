# all cells of a stage for picture.py: name, master, lower left corner, width, height in um; then the pins
read_db /work/results/asap7/hbf_link_dev/base/$::env(STAGE).odb
set b [ord::get_db_block]; set u [expr {double([$b getDbUnitsPerMicron])}]; set f [open /out/box_$::env(STAGE).txt w]
foreach i [$b getInsts] { set x [$i getBBox]; puts $f "C [$i getName] [[$i getMaster] getName] [expr {[$x xMin]/$u}] [expr {[$x yMin]/$u}] [expr {([$x xMax]-[$x xMin])/$u}] [expr {([$x yMax]-[$x yMin])/$u}]" }
foreach t [$b getBTerms] { set x [$t getBBox]; puts $f "P [$t getName] [$t getIoType] [expr {[$x xMin]/$u}] [expr {[$x yMin]/$u}] 0 0" }
close $f
exit
