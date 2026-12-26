# attn_turn: 1,312 wires from the end of one column to the beginning of the next, 198.72 um beside it, every one at a height of its own
include /proj/flow/npu_way.mk
export PDN_TCL         = /proj/flow/attn_turn_pdn.tcl
# config.mk puts pdn_post.tcl behind the standard grid only (PDN_TCL = pdn.tcl). A block with a grid file of its own has to name it, or the pieces of M4
# between the supply vias stay 46 nm high (V3.M4.AUX.2 at every one of the 23,569 crossings) and straps may end 11 nm too early
export POST_PDN_TCL    = /proj/flow/pdn_post.tcl
export AFTER_PDN_TCL   = /proj/flow/npu_post_pdn.tcl
export PRE_TAPCELL_TCL = /proj/flow/attn_turn_keep.tcl
