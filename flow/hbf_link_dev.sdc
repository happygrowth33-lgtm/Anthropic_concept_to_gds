# The reset may take four cycles to every register: hbf_link_cfg waits eight cycles before it moves, the adapter much longer.
source /proj/flow/hbf_wr_cores.sdc
# The time-outs of the activation are settings: nothing but software writes them, and on the die its port is tied off. They may take two cycles.
set settings [get_cells -quiet -hierarchical {*u_sfr.O_LP_LINKRESET_*_TIME_OUT_VALUE*}]
if {[llength $settings]} {
  set_multicycle_path 2 -setup -from $settings
  set_multicycle_path 1 -hold  -from $settings
}
