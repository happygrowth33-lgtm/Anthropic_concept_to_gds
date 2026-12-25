# Common to the level-2 cores of the expert engine (npu_act_seg, npu_rd_core, npu_mid_core), included by their .mk, which set CORE_W and CORE_H
# first: macros by <block>_place.txt, power grid with M7 pins, signal pins by <block>_pins.tcl or pins/<block>.txt (format of pins_window.tcl)
export SYNTH_HIERARCHICAL  = 0
export DIE_AREA            = 0 0 $(CORE_W) $(CORE_H)
export CORE_AREA           = 0.54 0.54 $(shell python3 -c "print(round($(CORE_W) - 0.54, 3), round($(CORE_H) - 0.54, 3))")
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/hbf_wr_cores_macros.tcl
export PDN_TCL             = /proj/flow/pdn.tcl
export PDN_TOP             = M7
export M5_OFFSET           = 0.240
export M7_PITCH            = 5.4
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/npu_post_pdn.tcl
export MAX_ROUTING_LAYER   = M7
export DONT_BUFFER_PORTS   = 1
# Wide registers behind one enable get clock gates of their own for every 40 neighbours, else the tree behind the gate is 100 ps late.
export PRE_RESIZE_TCL      = /proj/flow/split_gates.tcl
# Clock tree and reserves as measured on hbf_wr_ctl and hbf_blk (hbf_wr_cores.mk): strong buffers near to each other, long nets at the end of the
# tree cut and a tie cell for every copy of a clock gate (pre_cts); routed wires are up to 60 ps slower than those of the last repair, hold at FF is
# 20 ps worse than at TT.
export CTS_ARGS            = -sink_clustering_enable -repair_clock_nets -sink_clustering_size 25 -sink_clustering_max_diameter 20 -buf_list BUFx16f_ASAP7_75t_R -root_buf BUFx16f_ASAP7_75t_R -distance_between_buffers 40
export PRE_CTS_TCL         = /proj/flow/hbf_wr_cores_pre_cts.tcl
export SETUP_SLACK_MARGIN  = 60
export HOLD_SLACK_MARGIN   = 30
