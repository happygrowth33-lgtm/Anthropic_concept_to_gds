# hbf_ecc_dec (bch_dec, TAG_W 7) as a level-1 macro, four of them side by side at the bottom of hbf_rd_core.
# Code words come in at the bottom edge and decoded words leave at the top, bit i of both near the same x, so that the
# delay line of the data runs straight up and the core's wires do not have to cross. Pins after the power grid.
export IO_CONSTRAINTS =
export POST_PDN_TCL = /proj/flow/pins_window.tcl
# The root search reads its tables from everywhere in the block: about a third of the area is cells, the rest is room for
# wires on M2-M5 (a flat trial at 136 x 136 um with M2-M7 needed 57 % of all tracks after global routing). The placer
# has to spread the cells evenly instead of packing them to its usual 60 %.
export PLACE_DENSITY_LB_ADDON = 0.10
