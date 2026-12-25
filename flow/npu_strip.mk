# npu_strip (level 3): the part of a channel strip between flash end and HBM, 15 blocks and not one loose cell. All blocks stand where their pins
# face each other (npu_strip_place.txt, written by lay/npu/joints.py places), so every wire is a straight piece, an L or a Z: npu_strip_wires.tcl
# draws them in place of the router, which would need more than 6 GB for 4.3 mm2. The steps that work on cells hand their database on.
STRIP_H = $(shell awk '/^\# npu_strip/ {print $$5}' /proj/flow/npu_strip_place.txt)
export SYNTH_HIERARCHICAL  = 0
export SYNTH_SLANG_ARGS    = -DHARD_MACROS
export DIE_AREA            = 0 0 648.0 $(STRIP_H)
export CORE_AREA           = 0.54 0.54 647.46 $(shell python3 -c "print(round($(STRIP_H) - 0.54, 3))")
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/hbf_wr_cores_macros.tcl
export TAPCELL_TCL         = /proj/flow/npu_strip_rows.tcl
export PDN_TCL             = /proj/flow/npu_strip_m8.tcl
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/npu_strip_pins.tcl
export PRE_GLOBAL_PLACE_TCL = /proj/flow/npu_strip_pass.tcl
export PRE_RESIZE_TCL       = /proj/flow/npu_strip_pass.tcl
export PRE_DETAIL_PLACE_TCL = /proj/flow/npu_strip_pass.tcl
export PRE_CTS_TCL          = /proj/flow/npu_strip_pass.tcl
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/npu_strip_pass.tcl
export PRE_DETAIL_ROUTE_TCL = /proj/flow/npu_strip_wires.tcl
export PRE_FILLCELL_TCL     = /proj/flow/npu_strip_pass.tcl
export SKIP_ANTENNA_REPAIR_POST_DRT = 1
export MAX_ROUTING_LAYER   = M8
export DONT_BUFFER_PORTS   = 1
