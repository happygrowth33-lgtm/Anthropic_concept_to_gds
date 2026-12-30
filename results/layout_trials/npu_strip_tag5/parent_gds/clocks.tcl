# A minimal regression for the two real clock connections, including the reflected tile.
read_lef /OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7_tech_1x_201209.lef
read_lef /tmp/input/npu_spine.lef
read_lef /tmp/input/mac_tile_fp4_core.lef
read_def /tmp/input/clocks.def
source /proj/flow/npu_strip_wires.tcl
sg_draw
set n 0
foreach net [$::sg_block getNets] {
    if {[llength [$net getITerms]]!=2 || [$net getWire] eq "NULL"} { error "clock missing" }
    incr n
}
if {$n != 2} {error "expected two clock connections"}
write_def /tmp/trial/clocks.def
write_db /tmp/trial/clocks.odb
puts CLOCKS_WRITTEN
