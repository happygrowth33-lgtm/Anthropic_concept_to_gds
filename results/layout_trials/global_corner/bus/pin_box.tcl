read_db $::env(EDGE_DB)
set db [ord::get_db_block]
set ip [[$db findInst hold41793] findITerm A]
if {[$db getName] ne "npu_edge_a" || [[$ip getNet] getName] ne "net41999"} {error "invalid endpoint"}
set box [$ip getBBox]
puts "PIN_BOX [$box xMin] [$box yMin] [$box xMax] [$box yMax]"
foreach p [[[$ip getMTerm] getMaster] getMTerms] {
   if {[$p getName] ne "A"} {continue}
   foreach mp [$p getMPins] {
      foreach shape [$mp getGeometry] {
          puts "PIN_LAYER [[$shape getTechLayer] getName] [$shape xMin] [$shape yMin] [$shape xMax] [$shape yMax]"
      }
   }
}
puts "PIN_DONE"
