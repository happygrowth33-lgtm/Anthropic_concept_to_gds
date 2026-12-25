# Common to the level-2 cores of the expert engine (npu_act_seg, npu_rd_core, npu_mid_core), included by their .mk, which set CORE_W and CORE_H
# first: macros by <block>_place.txt, power grid with M7 pins, signal pins by <block>_pins.tcl or pins/<block>.txt (format of pins_window.tcl)
export SYNTH_HIERARCHICAL  = 0
export DIE_AREA            = 0 0 $(CORE_W) $(CORE_H)
export CORE_AREA           = 0.54 0.54 $(shell python3 -c "print(round($(CORE_W) - 0.54, 3), round($(CORE_H) - 0.54, 3))")
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/hbf_wr_cores_macros.tcl
export PDN_TCL             = /proj/flow/npu_cores_pdn.tcl
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = $(or $(wildcard /proj/flow/$(BLOCK)_pins.tcl),/proj/flow/pins_window.tcl)
export MAX_ROUTING_LAYER   = M7
export DONT_BUFFER_PORTS   = 1
