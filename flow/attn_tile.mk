# attn_tile (level 3): one FP8 tile of the attention unit, 128 rows: 16 groups in eight columns, head, 8 turns, 8 spines, trunk. Places:
# lay/npu/attn_joints.py
include /proj/flow/npu_joined.mk
export POST_PDN_TCL        = /proj/flow/attn_tile_pins.tcl
export PRE_DETAIL_ROUTE_TCL = /proj/flow/attn_tile_wires.tcl
