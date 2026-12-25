# attn_turn: 1,312 wires from the end of one column to the beginning of the next, 198.72 um beside it, every one at a height of its own
include /proj/flow/npu_way.mk
export PDN_TCL         = /proj/flow/attn_turn_pdn.tcl
export PRE_TAPCELL_TCL = /proj/flow/attn_turn_keep.tcl
