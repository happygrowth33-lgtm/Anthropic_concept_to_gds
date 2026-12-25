# Layout of a small block by itself, as proof: its cells stand flat in the strip of the channel later. Included by its <block>.mk
export CORE_UTILIZATION     = $(UTIL)
export CORE_ASPECT_RATIO    = 1
export CORE_MARGIN          = 2
export PDN_TCL              = /proj/flow/pdn.tcl
export PRE_RESIZE_TCL       = /proj/flow/split_gates.tcl
# from the global routing to the extraction at FF 28 to 41 ps of hold are lost (measured by `write`)
export HOLD_SLACK_MARGIN    = 45
