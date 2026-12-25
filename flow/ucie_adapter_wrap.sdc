# RDI: between the PHY and these pins lies hbf_die_band, wires and repeaters without a register. Of 1,000 ps the PHY has 200 and the band 450
# (die (layout), 25 Dec 15:56: 85 to 332 estimated after its placement, 592 in its first layout), so 350 ps before and after the clock edge are
# ours (TT). All sideband wires go the same way.
set_input_delay  [expr {$clk_period - 350}] -clock io [get_ports r_pl_*]
set_output_delay [expr {$clk_period - 350}] -clock io [get_ports r_lp_*]
# The first cell of the neighbour stands up to 150 um behind our edge, and between two macros nobody can put a repeater (die (layout), 17:05)
set_load 30 [all_outputs]
