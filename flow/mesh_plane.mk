# Trial of a tile (soc.md, section 17, row 3): one plane of a node with 64 bits of data (PARAMS="W 132"), 0.4 x 0.4 mm, pins of the four links where the
# neighbours have theirs. The socket of the unit lies at the edge too, because there is no unit. For synthesis alone nothing in here matters.
export DIE_AREA         = 0 0 400.032 400.140
export CORE_AREA        = 1.08 1.08 398.952 399.060
export IO_CONSTRAINTS   =
export POST_PDN_TCL     = /proj/flow/pins_window.tcl
export PLACE_DENSITY    = 0.50
export SYNTH_CANONICALIZE_TCL = /proj/flow/soc_same.tcl
