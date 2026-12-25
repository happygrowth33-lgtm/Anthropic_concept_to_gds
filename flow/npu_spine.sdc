# The outputs of the clock are compared with each other (npu_spine_post_cts.tcl, npu_spine_skew.tcl), not with a clock.
set_false_path -to [get_ports {ck_* grp*}]
set_load 65 [get_ports {ck_t*}]
set_load 12 [get_ports {ck_s* ck_a ck_b ck_m ck_h ck_f}]
# the reset may take four cycles to the farthest register, npu_spine.sv
set_multicycle_path 4 -setup -to [get_ports {rn_*}]
set_multicycle_path 3 -hold  -to [get_ports {rn_*}]
source /proj/flow/npu_cores.sdc
