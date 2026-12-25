# settings: they change only between two layers, when nothing is under way
set_multicycle_path -setup 3 -from [get_ports {cfg_*}]
set_multicycle_path -hold  2 -from [get_ports {cfg_*}]
