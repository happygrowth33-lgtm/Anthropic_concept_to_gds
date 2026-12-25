# Before global routing. Free room for the cells of the repairs that follow (room_dpl.tcl), and long wires on the thick layers: left alone, the router takes
# M2 and M3 for them as well (30 Ohm/um; M4, M5 19, M6, M7 12), and slews are over the limit after extraction (measured on hbf_die_band: 187 of them).
source /proj/flow/room_dpl.tcl
set_global_routing_layer_adjustment M2 0.95
set_global_routing_layer_adjustment M3 0.85
