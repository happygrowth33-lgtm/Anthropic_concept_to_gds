# npu_channel (level 4): one complete flash channel of the NPU, joining npu_flash_end and npu_strip.
include /proj/flow/npu_joined.mk
export PDN_TCL              = /proj/flow/npu_channel_pdn.tcl
export POST_PDN_TCL         = /proj/flow/npu_channel_pins.tcl
export PRE_DETAIL_ROUTE_TCL = /proj/flow/npu_channel_wires.tcl
export MAX_ROUTING_LAYER    = M9
