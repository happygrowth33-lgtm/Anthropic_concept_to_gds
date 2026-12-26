# lclk side (RDI): the neighbours use 200 ps each at their pins, 600 are left here. The clock may take 700: the registers of the PHY
# have to tick with those of the strip, so the PHY starts lclk earlier by this way and the tree of the strip, whatever they are.
set_output_delay 300 -clock io [get_ports s_lclk*]
create_clock -name ref -period 10000
set far_i [get_ports {m_all* m_cmd* f_rsp* s_rsp*}]
set far_o [get_ports {f_all* f_cmd* m_rsp* s_all* s_cmd* p_sb_rst_n* p_mb_rst_n*}]
unset_input_delay  -clock io $far_i
unset_output_delay -clock io $far_o
set_input_delay  0    -clock ref $far_i
set_output_delay 8800 -clock ref $far_o
# These wires belong to the reference clock (10 ns), and their clock goes along in the same bundle: the fifth of a 1 GHz period that signoff.tcl leaves the
# neighbour at every other pin does not count for them, the 1,200 ps above do
set own_pins [concat $far_i $far_o]
# The neighbour touches us: every output drives the wire inside it up to its first cell, up to 28 fF (die/look/edge_load.py).
set_load 30 [all_outputs]
