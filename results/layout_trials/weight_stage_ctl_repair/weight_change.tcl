if {$block ne "weight_stage_ctl" || $dbu != 1000} {error "Wrong baseline"}
foreach fix $fixes {
  lassign $fix netName drv master count x y cell sinks
  set wire [$db_block findNet $netName]
  set output [$wire getFirstOutput]
  if {[[$output getInst] getName] ne $drv || [[[$output getInst] getMaster] getName] ne $master || [llength [$wire getITerms]]!=$count+1} { error "Wrong topology for $netName" }
  set loads {}
  foreach nm $sinks {
    set it [$db_block findITerm $nm]
    if {$it eq "NULL" || [[$it getNet] getName] ne $netName || ![$it isInputSignal]} {error "Wrong load $nm"}
    lappend loads [get_pins $nm]
  }
  incr n
  set inst [sta::sta_to_db_inst [insert_buffer -buffer_cell $cell -load_pins $loads -buffer_name eco_slew_$n -net_name eco_branch_$n]]
  lassign [xy $output] dx dy
  set loc [place_near $inst $x $y $dx $dy]
  puts "SLEW ECO $netName $cell [llength $sinks] loads at $loc"
  set stem [[$inst findITerm A] getNet]
  set branch [[$inst findITerm Y] getNet]
  if {$branch eq "NULL" || $stem eq "NULL" || $stem eq $branch || [llength [$branch getITerms]] != 1+[llength $sinks]} {error "bad connection on $netName"}
  foreach nm $sinks {
    if {[[[$db_block findITerm $nm] getNet] getName] ne [$branch getName]} {error "wrong branch $nm"}
  }
  puts "SPLIT [$stem getName] -> [$branch getName]"
  lappend cut [$stem getName] [$branch getName]
}
# Keep net326's M4 via patch clear of the power stripe at (22.956,67.230).
set tie [$db_block findNet net326]
if {$tie eq "NULL" || [[[$tie getFirstOutput] getInst] getName] ne "_150343__327"} {error "unexpected net326"}
lappend cut net326
odb::dbObstruction_create $db_block [[ord::get_db_tech] findLayer M4] 22876 67255 22888 67265
check_placement -placeable -verbose
