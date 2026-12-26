# What a layout database really contains, for flow/plan/read_layouts.py: outline, cells, inner blocks with their places, every signal pin, and the outlines of
# the inner blocks as they stood when this level was joined. Runs in the container of the flow; /t holds list.txt (lines: <key of stages.json> <database>) and out/.
#   openroad -exit -no_splash read_odb.tcl
proc um {v u} { return [format %.4f [expr {double($v) / $u}]] }
proc box {x u} { return "[um [$x xMin] $u] [um [$x yMin] $u] [um [$x xMax] $u] [um [$x yMax] $u]" }
proc one {name odb} {
  set db [odb::dbDatabase_create]; odb::read_db $db $odb
  set b [[$db getChip] getBlock]; set u [$b getDbUnitsPerMicron]; set f [open /t/out/$name.txt w]
  puts $f "die [box [$b getDieArea] $u] [$b getName]"; puts $f "core [box [$b getCoreArea] $u] [llength [$b getRows]]"
  set std 0.0; set mac 0.0; set fil 0.0; set ns 0; set nm 0; set nf 0; set seen {}
  foreach i [$b getInsts] {
    set m [$i getMaster]; set n [$m getName]; set a [expr {double([$m getWidth]) * [$m getHeight] / $u / $u}]
    if {[$m isBlock]} { incr nm; set mac [expr {$mac + $a}]; puts $f "M [$i getName] $n [box [$i getBBox] $u] [$i getOrient]"; dict set seen $n $m
    } elseif {[regexp {^(TAP|FILL|DECAP)} $n]} { incr nf; set fil [expr {$fil + $a}]
    } else { incr ns; set std [expr {$std + $a}] }
  }
  puts $f "area [format %.3f $std] [format %.3f $mac] [format %.3f $fil] $ns $nm $nf"
  foreach t [$b getBTerms] { foreach p [$t getBPins] { foreach x [$p getBoxes] {
    if {[$x getTechLayer] ne "NULL" && [$t getSigType] ni {POWER GROUND}} { puts $f "P [$t getName] [$t getIoType] [$t getSigType] [[$x getTechLayer] getName] [box $x $u]" }
  } } }
  close $f; set f [open /t/out/$name.masters w]
  dict for {n m} $seen {
    if {[regexp {^(ram|sram|fakeram|rom)} $n]} { continue }
    puts $f "MASTER $n [expr {double([$m getWidth]) / $u}] [expr {double([$m getHeight]) / $u}]"
    foreach t [$m getMTerms] { if {[$t getSigType] in {POWER GROUND}} { continue }
      foreach p [$t getMPins] { foreach x [$p getGeometry] { puts $f "P [$t getName] [[$x getTechLayer] getName] [um [expr {([$x xMin] + [$x xMax]) / 2.0}] $u] [um [expr {([$x yMin] + [$x yMax]) / 2.0}] $u]" } } }
  }
  close $f; odb::dbDatabase_destroy $db
}
foreach line [split [string trim [read [open /t/list.txt]]] "\n"] {
  lassign $line name path; if {[file exists /t/out/$name.ok]} { continue }
  if {[catch {one $name $path} e]} { puts "ERROR $name $e" } else { close [open /t/out/$name.ok w]; puts "$name $path" }
}
puts END
