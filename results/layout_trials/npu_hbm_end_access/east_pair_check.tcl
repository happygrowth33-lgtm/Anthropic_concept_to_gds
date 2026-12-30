# Run on a fresh process after floorplanning and again after global routing.
read_db $::env(INPUT_ODB)
set db [ord::get_db_block]
proc rect {b} {return [list [$b xMin] [$b yMin] [$b xMax] [$b yMax]]}
if {[$db getName] ne "npu_hbm_end" || [$db getDbUnitsPerMicron]!=1000 || [rect [$db getDieArea]] ne {0 0 243648 64800}} {
 error "unexpected die"
}
set f [open $::env(OUTPUT_TABLE) w]
set count 0
set moves 0
foreach i [$db getInsts] {
 if {![[$i getMaster] isBlock]} continue
 set name [string map {\\ {}} [$i getName]]
 set loc [rect [$i getBBox]]
 puts $f "SRAM [$i getName] [[$i getMaster] getName] [$i getOrient] $loc"
 incr count
 if {[regexp {^u_hw\.ram\.u_m\.m\.col\[(14|15)\]\.u_ram$} $name -> col]} {
  set expected [dict get {14 {223344 34560 228960 62208} 15 {231120 34560 236736 62208}} $col]
  if {$loc ne $expected || [$i getOrient] ne "R0"} {error "unexpected macro $name $loc $expected"}
  puts "PAIR_SRAM $col $loc"
  incr moves
 }
 foreach supply {VDD VSS} {
  set term [$i findITerm $supply]
  if {$term eq "NULL" || [$term getNet] eq "NULL" || [[$term getNet] getName] ne $supply} {error "power pin $supply $name"}
 }
}
if {$moves!=2 || $count!=24} {error "unexpected SRAM count"}
set ports 0
foreach pin [$db getBTerms] {
 foreach p [$pin getBPins] {
  foreach box [$p getBoxes] {puts $f "IO [$pin getName] [[$box getTechLayer] getName] [rect $box]"}
 }
 incr ports
}
puts $f "PORTS $ports"
close $f
if {$ports!=10058} {error "port count $ports"}
foreach name {VSS VDD} {
 set pairs {}
 foreach wire [[$db findNet $name] getSWires] {
  foreach b [$wire getWires] {
   if {[$b isVia] || [[$b getTechLayer] getName] ne "M5"} continue
   if {[$b xMin]>229400 && [$b xMax]<230600 && [$b yMax]>35000} {lappend pairs [rect $b]}
  }
 }
 puts "CHANNEL_M5 $name [llength $pairs] [lrange $pairs 0 2]"
 if {![llength $pairs]} {error "supply missing in the new channel"}
}
if {[string match */2_floorplan.odb $::env(INPUT_ODB)]} {
 foreach name {VSS VDD} { check_power_grid -floorplanning -net $name }
} else {
 check_placement -placeable -verbose
 foreach name {VSS VDD} { check_power_grid -net $name }
}
puts "PAIR_OK $ports $count $moves"
