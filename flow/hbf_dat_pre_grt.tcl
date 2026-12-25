# Before global routing. 396 of the 712 wires fw_data come down from the registers between the first two rows of memories to their pins at the left
# edge, over a memory with nothing but wires above it. With the usual 25 % of the tracks held back, 11 to 12 wires stood against 10 tracks there after
# 10 rounds (1,225 cells of the grid, 168 wires too many). Nothing on these layers needs the reserve there: no pins, no cells.
set_global_routing_layer_adjustment M5-M7 0.15
# repeaters in front of the output pins
source /proj/flow/hbf_wr_cores_pre_grt.tcl
