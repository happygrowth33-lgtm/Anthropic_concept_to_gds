# Recreate every signal wire from the same DB and the proposed flow drawer.
read_db /work/results/asap7/attn_tile/base/6_final.odb
source /tmp/tile/attn_tile_wires.tcl
set removed 0
foreach net [$::sg_block getNets] {
  if {[$net getSigType] ni {POWER GROUND} && [$net getWire] ne "NULL"} {
    odb::dbWire_destroy [$net getWire]
    incr removed
  }
}
if {$removed!=34987} {error "unexpected baseline route count"}
# The checkpoint already has a nondefault rule and clock bar via. Those
# objects do not participate in this tile's signal wiring. Retain both.
tile_signals
check_placement -placeable -verbose
write_def /tmp/tile/native.def
puts "TILE_NATIVE $removed redrawn"
