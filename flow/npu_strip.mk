# npu_strip (level 3): the part of a channel strip between flash end and HBM, 15 blocks. Places: lay/npu/joints.py places
include /proj/flow/npu_joined.mk
export POST_PDN_TCL        = /proj/flow/npu_strip_pins.tcl
