# Layout trial of a link (docs/design/mesh.md, "Timing of a link"):
#   GATE=1 PARAMS="W 132" FILES="rtl/soc/soc_sync.sv rtl/soc/link_hello.sv rtl/soc/link_word.sv rtl/soc/ss_port.sv flow/soc_trial.sv" flow/run_orfs.sh soc_trial asap7 1000 0 /work/results/asap7/soc_trial/base/5_2_route.odb
#   flow/soc_link_sta.sh <folder of the run>
# Half a tile of 2.15 mm; the 270 wires of the link lie 0.23 um apart, as many per um as the 5,512 wires on the 1.27 mm of a real tile.
export SYNTH_CANONICALIZE_TCL = /proj/flow/soc_same.tcl
export DIE_AREA         = 0 0 1075.032 69.12
export CORE_AREA        = 1.08 1.08 1073.952 68.04
export PDN_TCL          = /proj/flow/pdn.tcl
export PDN_TOP          = M7
export IO_CONSTRAINTS   =
export POST_PDN_TCL     = /proj/flow/pins_window.tcl /proj/flow/soc_wires.tcl
# edge, place of the first repeater, step, number, cell: 107.5 um from repeater to repeater, across the edge between two tiles as well
export SOC_WIRES        = left 53.75 107.5 9 BUFx12f_ASAP7_75t_R
export DONT_BUFFER_PORTS = 1
export PLACE_DENSITY    = 0.45
export GPL_TIMING_DRIVEN = 0
export GPL_ROUTABILITY_DRIVEN = 0
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/soc_trial_grt.tcl
