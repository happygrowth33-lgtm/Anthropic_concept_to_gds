# Take pin locations from the same fixed-feedthrough checkpoint as the five-iteration comparison.
read_db /tmp/fixed/full.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_mid_core" || [$b getDbUnitsPerMicron]!=1000 || [llength [$b getInsts]]!=74178} {error "wrong design or revision"}
proc clean {name} {return [string map {\\ {}} $name]}
set rows [open /work/rows.tsv w]
foreach row [$b getRows] {
  set box [$row getBBox]
  puts $rows "[$box xMin]\t[$box yMin]\t[$box xMax]\t[$box yMax]\t[$row getOrient]\t[[$row getSite] getWidth]"
}
close $rows
set cells [open /work/cells.tsv w]
set pins [open /work/pins.tsv w]
set n 0
foreach inst [$b getInsts] {
  set bb [$inst getBBox]
  set id [$inst getName]
  puts $cells "$id\t[[$inst getMaster] getName]\t[$bb xMin]\t[$bb yMin]\t[$bb xMax]\t[$bb yMax]\t[$inst getOrient]\t[$inst isFixed]"
  if {[$inst isBlock] && [[$inst getMaster] getName] ne "swiglu_lane"} {continue}
  if {[$bb xMax]<199000} {continue}
  foreach it [$inst getITerms] {
    set net [$it getNet]
    if {$net eq "NULL" || [$net getSigType] ne "SIGNAL"} {continue}
    lassign [$it getAvgXY] ok x y
    if {!$ok} {error "pin position $id"}
    set m [$it getMTerm]
    puts $pins "[clean [$net getName]]\t$id\t[$m getName]\t[$m getIoType]\t$x\t$y"
    incr n
  }
}
close $pins
close $cells
puts "GATHER_PINS $n"
