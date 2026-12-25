# Before global routing: long wires on the thick layers. Left alone, the router put 1.7 of 3.6 m on M2 and M3 (30 ohm/um, M4 and M5 18, M6 12), and 187
# slews were over the limit after extraction (worst 590 ps of 320 at a wire of 186 um on M2). M2 and M3 keep what the pins of the cells need.
set_global_routing_layer_adjustment M2 0.95
set_global_routing_layer_adjustment M3 0.85
