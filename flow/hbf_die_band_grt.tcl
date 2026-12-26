# Before global routing: long wires on the thick layers. Left alone, the router put 1.7 of 3.6 m on M2 and M3 (30 ohm/um, M4 and M5 18, M6 12), and 187
# slews were over the limit after extraction (worst 590 ps of 320 at a wire of 186 um on M2). M2 and M3 keep what the pins of the cells need.
set_global_routing_layer_adjustment M2 0.95
set_global_routing_layer_adjustment M3 0.85
# Then the output pins: their drivers (BUFx24) stand 143 um away on average, and with the 30 fF of the neighbour's wire 4,742 of 9,093 outputs of the odd band were over the 320 ps
# of the library behind the clock tree (worst 646), without a message. A BUFx8 beside every pin: worst 50 ps, 8,980 cells more, and the way through the band 35 ps faster.
source /proj/flow/host_ports.tcl
