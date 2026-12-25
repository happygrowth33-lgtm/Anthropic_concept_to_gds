# The strip of one channel (level 3): nine cores as macros, flat cells in the bands between them. Everything about places comes from the
# floor plan, lay/plan/channel.py: it writes _place.txt, _clock.txt and pins/hbf_base_die_ch.txt.
#   lay.py add hbf_base_die_ch 1000 FILES="$(cat lay/chan/files.txt) rtl/lay/strip_boxes.sv" PARAMS="STAGES 0" MACROS="<folder of every core>" ... (lay/chan/trial.sh writes it)
export SDC_FILE            = /proj/flow/hbf_base_die_ch.sdc
export SYNTH_HIERARCHICAL  = 0
# the chains of the resets are equal, the copies of the gate too: they must not become one
export SYNTH_KEEP_MODULES  = hbf_rst_way hbf_way_open
# state machines keep the encoding of the RTL, so every flip-flop of the netlist has its partner there (lay/chan/lec)
export SYNTH_ARGS          = -nofsm
export DIE_AREA            = 0 0 643.68 2488.32
export CORE_AREA           = 0.54 0.54 643.14 2487.78
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/hbf_wr_cores_macros.tcl
export PDN_TCL             = /proj/flow/hbf_base_die_ch_pdn.tcl
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/hbf_base_die_ch_pdn_post.tcl
# the two flip-flops of every synchroniser side by side in one row: here their wires are closed for repairs, _post_gp.tcl puts them together
export PRE_FLOORPLAN_TCL   = /proj/flow/sync_pairs.tcl
# the legaliser and its checks in eight bands: 0.5 GB on top of the rest instead of 4.3 GB (four bands: killed at 2.25 GB in the clock step)
export DP_BANDS             = 8
export PRE_DETAIL_PLACE_TCL = /proj/flow/dp_bands.tcl
export PRE_PDN_TCL          = /proj/flow/dp_bands.tcl
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/dp_bands.tcl
export PRE_FILLCELL_TCL     = /proj/flow/dp_bands.tcl
# registers of the long ways at planned places, repeaters along the free way round the macros (the placer only sees straight lines)
export WAY_PLAN            = /proj/flow/hbf_base_die_ch_ways.tcl
export PRE_GLOBAL_PLACE_TCL  = /proj/flow/way_plan.tcl
export POST_GLOBAL_PLACE_TCL = /proj/flow/hbf_base_die_ch_post_gp.tcl
export GPL_TIMING_DRIVEN   = 0
export GPL_ROUTABILITY_DRIVEN = 0
export MAX_ROUTING_LAYER   = M7
# hold loses 17 to 20 ps from the global routing to the extraction and up to 20 more at FF (measured by write in three cores)
export HOLD_SLACK_MARGIN   = 40
# the strip has nearly only long ways, M4 to M7: 16.5 Ohm/um in place of the 26.6 of M2 and M3 until they are routed
export LAYER_PARASITICS_FILE = /proj/flow/long_wires_rc.tcl
export DONT_BUFFER_PORTS   = 1
# clock by plan: lines and branches before clock_tree_synthesis, all branches made equally late and the timing repaired after it
export CLOCK_PORT          = lclk
export CLOCK_ALSO          = refclk
export CLOCK_PLAN          = /proj/flow/hbf_base_die_ch_clock.tcl
export CLOCK_DEPTHS        = /proj/flow/hbf_base_die_ch_depths.txt
export PRE_CTS_TCL         = /proj/flow/hbf_base_die_ch_pre_cts.tcl
export POST_CTS_TCL        = /proj/flow/clock_plan.tcl
export SKIP_CTS_REPAIR_TIMING = 1
# STOP=<step>: the run ends before that step (a trial of the steps before it)
ifneq ($(strip $(STOP)),)
export PRE_$(STOP)_TCL     = /proj/flow/stop.tcl
endif
