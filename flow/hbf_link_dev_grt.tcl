# Before global routing: fewer long wires on the thin layers. In the run before, 53 % of 3.4 m were on M2 and M3 (30 ohm/um; M4 and M5 18, M6 and M7 12), and
# the slews of long bundles are over the limit there after extraction (measured on hbf_die_band). Counted grid cell by grid cell on that run (link/layers.py):
# with 0.60 and 0.50, 0.4 % of the horizontal and 0.05 % of the vertical wires find no track on their way and must go around; with 0.95 and 0.85 (a block
# of wires only) it would be 7 % and 2 %, because the cells and the buses of the packing need these layers.
set_global_routing_layer_adjustment M2 0.60
set_global_routing_layer_adjustment M3 0.50
