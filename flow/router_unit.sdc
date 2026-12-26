# router_unit: settings stand still while jobs run
set_multicycle_path -setup 3 -from [get_ports {cfg_*}]
set_multicycle_path -hold  2 -from [get_ports {cfg_*}]
source /proj/flow/npu_cores.sdc
