# Common to the level-2 cores hbf_wr_ctl, hbf_wr_dat and hbf_blk (included by their .mk, which set CORE_W and CORE_H first):
# macros by <block>_place.txt, power grid with M7 pins, signal pins by pins/<block>.txt (format of pins_window.tcl)
export SYNTH_HIERARCHICAL  = 0
export DIE_AREA            = 0 0 $(CORE_W) $(CORE_H)
export CORE_AREA           = 0.54 0.54 $(shell python3 -c "print(round($(CORE_W) - 0.54, 3), round($(CORE_H) - 0.54, 3))")
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/hbf_wr_cores_macros.tcl
export PDN_TCL             = /proj/flow/hbf_wr_cores_pdn.tcl
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/hbf_wr_cores_post_pdn.tcl
export MAX_ROUTING_LAYER   = M7
export DONT_BUFFER_PORTS   = 1
# instead of a buffer at every pin: one where the driver of an output stands far away
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/hbf_wr_cores_pre_grt.tcl
include /proj/flow/hbf_wr_cores_tree.mk
