set_false_path -to [get_ports {ck_*}]
set_multicycle_path 4 -setup -to [get_ports {rn_*}]
set_multicycle_path 3 -hold  -to [get_ports {rn_*}]
set_load 12 [get_ports {ck_*}]
set_load 25 [get_ports {rn_*}]
source /proj/flow/npu_cores.sdc
