# Hard macros of the NPU (npu): included by their .mk. The power grid is the common one of all blocks with HARD (config.mk). After it the pins,
# if the block has exact places for them.
export POST_PDN_TCL   = /proj/flow/npu_post_pdn.tcl
# registers behind one enable get clock gates of their own for every 40 neighbours, else the tree behind the gate is 100 ps late
export PRE_RESIZE_TCL = /proj/flow/split_gates.tcl
