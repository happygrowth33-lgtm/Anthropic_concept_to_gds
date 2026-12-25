# Resistance and capacitance of a wire as the tools assume them before the wires are routed, for cores of level 2: their long ways run on M5 to M7 over
# the macros. The kit takes 26.6 Ohm/um (M2, M3) for all, its own table and its extraction rules have 19.0 on M5, 11.9 on M6, 12.5 on M7: 1.5 times as many
# repeaters as needed, and there is hardly any room for them. LAYER_PARASITICS_FILE of <block>.mk; read/paths.tcl reads it too.
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
set_wire_rc -signal -resistance 1.65E-02 -capacitance 1.70E-01
