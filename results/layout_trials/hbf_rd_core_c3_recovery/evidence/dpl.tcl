read_db /tmp/orig.odb
set b [ord::get_db_block]
if {[$b getName] ne "hbf_rd_core" || [$b getDbUnitsPerMicron]!=1000} {error "wrong input"}
set n [llength [$b getInsts]]
set nets [llength [$b getNets]]
puts "SCOPE $n $nets [llength [$b getBTerms]]"
proc snapshot {b label} {
  set g [open /work/$label.tsv w]
  foreach inst [$b getInsts] {
    puts $g [join [list [$inst getName] [[$inst getMaster] getName] [$inst getPlacementStatus] [$inst getOrient] {*}[$inst getLocation]] "\t"]
  }
  close $g
}
snapshot $b before
set f [open /work/rows.tsv w]
foreach r [$b getRows] {
    set box [$r getBBox]
    puts $f [join [list [$r getName] [$box xMin] [$box yMin] [$box xMax] [$box yMax] [$r getOrient] [$r getSpacing] [$r getSiteCount]] "\t"]
}
close $f
set f [open /work/masters.tsv w]
foreach inst [$b getInsts] {
    set m [$inst getMaster]
    set name [$m getName]
    if {![info exists seen($name)]} {
      set seen($name) 1
      puts $f [join [list $name [$m getWidth] [$m getHeight]] "\t"]
    }
}
close $f
set result [catch {check_placement -placeable -verbose} err]
puts "BEFORE $result $err"
if {$result} {
  if {$::env(DPL_RUN) eq "diamond"} {
    detailed_placement -use_diamond_legalizer -incremental -max_displacement {1100 300}
  } elseif {$::env(DPL_RUN) eq "full"} {
    detailed_placement -use_diamond_legalizer -max_displacement {1100 300}
  } elseif {$::env(DPL_RUN) eq "inc"} {
    detailed_placement -incremental -max_displacement {1100 300}
  } else {error "no selection"}
}
check_placement -placeable -verbose
if {[llength [$b getNets]]!=$nets || [llength [$b getInsts]]!=$n} {error "count changed"}
snapshot $b after
puts "CLEAN $n $nets"
write_db /work/restored.odb
puts "SAVED"
