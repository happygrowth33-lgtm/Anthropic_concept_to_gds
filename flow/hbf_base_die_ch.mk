# The strip of one channel (level 3): nine cores as macros, flat cells in the bands between them. Everything about places comes from the
# floor plan, lay/plan/channel.py: it writes _place.txt, _clock.txt and pins/hbf_base_die_ch.txt.
#   lay.py add hbf_base_die_ch 1000 FILES="$(cat lay/chan/files.txt) rtl/hbf/strip_boxes.sv" PARAMS="STAGES 0" MACROS="<run or folder of every core>" ...
export SDC_FILE            = /proj/flow/hbf_base_die_ch.sdc
export SYNTH_HIERARCHICAL  = 0
# the chains of the resets are equal: they must not become one
export SYNTH_KEEP_MODULES  = hbf_rst_way
export DIE_AREA            = 0 0 643.68 2488.32
export CORE_AREA           = 0.54 0.54 643.14 2487.78
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/hbf_wr_cores_macros.tcl
export PDN_TCL             = /proj/flow/hbf_base_die_ch_pdn.tcl
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/pins_window.tcl
export MAX_ROUTING_LAYER   = M7
export DONT_BUFFER_PORTS   = 1
# clock by plan: lines and branches before clock_tree_synthesis, all branches made equally late and the timing repaired after it
export CLOCK_PORT          = lclk
export CLOCK_PLAN          = /proj/flow/hbf_base_die_ch_clock.tcl
export PRE_CTS_TCL         = /proj/flow/clock_plan.tcl
export POST_CTS_TCL        = /proj/flow/clock_plan.tcl
export SKIP_CTS_REPAIR_TIMING = 1
# STOP=<step>: the run ends before that step (a trial of the steps before it)
ifneq ($(strip $(STOP)),)
export PRE_$(STOP)_TCL     = /proj/flow/stop.tcl
endif
