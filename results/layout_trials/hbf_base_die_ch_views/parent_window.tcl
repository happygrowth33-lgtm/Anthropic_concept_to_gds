# Read the actual M4 landing pads of the parent, including the via enclosures.
read_db /tmp/in/2_4_floorplan_pdn.odb
set b [ord::get_db_block]
if {[$b getName] ne "hbf_base_die_ch"} {error "wrong design"}
set fp [open /tmp/out/parent_m4.tsv w]
puts $fp "net\tkind\tx1\ty1\tx2\ty2"
set hits 0
proc observe {net kind shape dx dy} {
  if {[[$shape getTechLayer] getName] ne "M4"} {return}
  set x1 [expr {[$shape xMin]+$dx}]
  set y1 [expr {[$shape yMin]+$dy}]
  set x2 [expr {[$shape xMax]+$dx}]
  set y2 [expr {[$shape yMax]+$dy}]
  if {$x1>433148 || $x2<430852 || $y1>379800 || $y2<140400} {return}
  puts $::fp "$net\t$kind\t$x1\t$y1\t$x2\t$y2"
  incr ::hits
}
foreach net [$b getNets] {
  if {[$net getSigType] ni {POWER GROUND}} {continue}
  set n [$net getName]
  foreach w [$net getSWires] {
    foreach box [$w getWires] {
      if {[$box xMin]>433148 || [$box xMax]<430852 || [$box yMin]>379800 || [$box yMax]<140400} {continue}
      if {![$box isVia]} {observe $n wire $box 0 0;continue}
      set via [$box getBlockVia]
      if {$via eq "NULL"} {set via [$box getTechVia]}
      lassign [$box getViaXY] dx dy
      foreach shape [$via getBoxes] {observe $n via $shape $dx $dy}
    }
  }
}
close $fp
puts "PARENT_M4 pads $hits"
