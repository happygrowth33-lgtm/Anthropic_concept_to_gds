# hbm_ctrl_ram: cfg is static while traffic runs; stat counters are free-running
set_multicycle_path -setup 3 -from [get_ports {cfg*}]
set_multicycle_path -hold  2 -from [get_ports {cfg*}]
set_multicycle_path -setup 2 -to [get_ports {stat*}]
set_multicycle_path -hold  1 -to [get_ports {stat*}]
source /proj/flow/npu_cores.sdc
